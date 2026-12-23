# Copyright (C) 2026 Matheus Alves
# SPDX-License-Identifier: GPL-3.0-only
"""CLI do daemon (00-visao-geral secao 7).

Etapa 1: run, print-token, rotate-token, config get|set, secrets clear.
Etapa 4 (spec 04): stop, activate, deactivate, setup-user, pengu-install, pengu-uninstall,
uninstall-cleanup, autostart on|off, self-test. Sem argumentos, o executavel empacotado roda
`run --idle` (atalho do menu Iniciar).
Dev (AJ-05): `run --replay <cenario>` liga o daemon a um FakeLcu tocando o cenario.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import socket
import sys
import time
import tomllib
from pathlib import Path
from typing import Any

import httpx2
from aiolimiter import AsyncLimiter

from draftsage import __version__
from draftsage.config.migrations import MigrationError
from draftsage.config.secrets import clear_anthropic_key
from draftsage.config.settings import (
    ConfigError,
    Paths,
    Settings,
    load_settings,
    set_user_value,
)
from draftsage.core.instance import (
    InstanceLock,
    ShutdownEvent,
    instance_running,
    load_or_create_token,
    remove_bridge,
    rotate_token,
    signal_shutdown,
)
from draftsage.core.supervisor import Context
from draftsage.launcher import autostart, frozen
from draftsage.lcu.connector import LcuConnector
from draftsage.lcu.discovery import ClientWatch, Discovery
from draftsage.obs.logging import configure_logging, get_logger
from draftsage.storage.db import Database
from draftsage.storage.db import MigrationError as DbMigrationError

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_CONFIG = 3
EXIT_NO_PORT = 4
EXIT_MIGRATION = 5


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="draftsage")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--data-dir", help=r"pasta de dados (padrao %%LOCALAPPDATA%%\draftsage)")
    sub = p.add_subparsers(dest="cmd", required=True)

    run = sub.add_parser("run", help="sobe o daemon")
    run.add_argument("--idle", action="store_true")
    run.add_argument("--data-dir", dest="run_data_dir")
    run.add_argument("--log-level", choices=["debug", "info", "warning", "error"])
    run.add_argument("--port", type=int)
    run.add_argument("--no-tray", action="store_true", help="sem icone na bandeja")
    rp = run.add_argument_group("modo replay (dev, AJ-05)")
    rp.add_argument("--replay", metavar="CENARIO", help="pasta de cenario ou .jsonl(.gz)")
    rp.add_argument("--velocidade", type=float, default=1.0, help="fator de velocidade")
    rp.add_argument("--pausa-max-ms", type=int, default=None, help="encurta pausas longas")
    rp.add_argument("--porta-fake", type=int, default=0, help="porta do FakeLcu (0 = livre)")
    rp.add_argument("--pausar-em", type=_parse_t, default=None, help="congela em mm:ss ou s")
    rp.add_argument("--escritas", help="JSONL das escritas (padrao logs/replay-*-escritas)")

    sub.add_parser("print-token", help="mostra o token da API")
    sub.add_parser("rotate-token", help="gera token novo")

    cfg = sub.add_parser("config", help="le ou altera config.toml")
    cfg_sub = cfg.add_subparsers(dest="config_cmd", required=True)
    get = cfg_sub.add_parser("get")
    get.add_argument("key", nargs="?")
    st = cfg_sub.add_parser("set")
    st.add_argument("key")
    st.add_argument("value")

    sec = sub.add_parser("secrets", help="segredos no Credential Manager")
    sec_sub = sec.add_subparsers(dest="secrets_cmd", required=True)
    sec_sub.add_parser("clear")

    stop = sub.add_parser("stop", help="pede para o daemon desta sessao sair e espera")
    stop.add_argument("--timeout", type=float, default=20)
    sub.add_parser("activate", help="liga o injetor (UAC so na primeira vez)")
    sub.add_parser("deactivate", help="desliga o injetor (apaga o ponteiro, sem UAC)")
    su = sub.add_parser("setup-user", help="passos por usuario do instalador")
    su.add_argument("--mode", choices=["injector", "pengu", "keep"], default="keep")
    su.add_argument("--sources", choices=["on", "off"], default="on")
    su.add_argument("--autostart", choices=["on", "off"], default="on")
    sub.add_parser("pengu-install", help="copia o painel para os plugins do Pengu")
    sub.add_parser("pengu-uninstall", help="remove o painel dos plugins do Pengu")
    uc = sub.add_parser("uninstall-cleanup", help="limpeza por usuario na desinstalacao")
    uc.add_argument("--purge", action="store_true", help=r"apaga %%LOCALAPPDATA%%\draftsage")
    au = sub.add_parser("autostart", help="inicia com o Windows (HKCU Run)")
    au.add_argument("state", choices=["on", "off"])
    sub.add_parser("self-test", help="confere imports e arquivos embutidos do executavel")
    return p


def _parse_t(raw: str) -> int:
    """`mm:ss` ou segundos -> ms."""
    try:
        if ":" in raw:
            m, sec = raw.split(":", 1)
            return int((int(m) * 60 + float(sec)) * 1000)
        return int(float(raw) * 1000)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"tempo invalido: {raw}") from e


def _paths(args: argparse.Namespace) -> Paths:
    data_dir = getattr(args, "run_data_dir", None) or args.data_dir
    return Paths(Path(data_dir)) if data_dir else Paths.default()


def _parse_value(raw: str) -> Any:
    try:
        return tomllib.loads(f"v = {raw}")["v"]
    except tomllib.TOMLDecodeError:
        return raw


def _lookup(data: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        if not isinstance(data, dict) or part not in data:
            raise KeyError(dotted)
        data = data[part]
    return data


async def _serve(
    settings: Settings,
    paths: Paths,
    shutdown: ShutdownEvent,
    token: str,
    sock: socket.socket,
    replay_args: argparse.Namespace | None = None,
) -> None:
    from draftsage.api.app import create_app
    from draftsage.api.bootstrap import run_daemon
    from draftsage.api.deps import build_core
    from draftsage.builds.arena import ArenaData, LolalyticsArena
    from draftsage.builds.cache import BuildCache
    from draftsage.builds.chain import BuildChain
    from draftsage.builds.lolalytics import LolalyticsProvider
    from draftsage.builds.lolalytics_matchup import LolalyticsMatchupProvider
    from draftsage.builds.matchup_cache import MatchupCache
    from draftsage.builds.matchup_chain import MatchupChain
    from draftsage.builds.mobalytics import MobalyticsProvider
    from draftsage.builds.mobalytics_matchup import MobalyticsMatchupProvider
    from draftsage.builds.opgg_matchup import OpggMatchupProvider
    from draftsage.builds.opgg_mcp import OpggMcpProvider, limited, mcp_tool_caller
    from draftsage.builds.provider import user_agent
    from draftsage.builds.static_data import StaticDataLoader
    from draftsage.features.auto_import import Builds
    from draftsage.matchup.lane_priors import LanePriors

    ctx = Context(settings=settings, paths=paths)
    db = Database(paths.state_db)
    await db.open()
    b = settings.builds
    async with (
        contextlib.AsyncExitStack() as stack,
        httpx2.AsyncClient(
            headers={"User-Agent": user_agent(b.user_agent)}, timeout=b.timeout_s
        ) as client,
    ):
        watch: ClientWatch
        player = None
        if replay_args is not None:
            from draftsage.dev.replay import open_replay

            watch, player = await open_replay(stack, replay_args, paths)
        else:
            watch = Discovery(
                settings.lcu.league_dir,
                clock=ctx.clock,
                poll_idle_s=settings.system.poll_idle_s,
                poll_active_s=settings.system.poll_active_s,
            )
        static = StaticDataLoader(client, paths.root / "static")
        # Um limitador por dominio (1 req/s), dividido entre builds, matchup e priors.
        lolalytics_limit, mobalytics_limit, opgg_limit = (AsyncLimiter(1, 1) for _ in range(3))
        opgg_call = limited(mcp_tool_caller(timeout_s=b.timeout_s), opgg_limit)
        chain = BuildChain(
            [
                OpggMcpProvider(static, opgg_call),
                LolalyticsProvider(client, static, lolalytics_limit),
                MobalyticsProvider(client, static, mobalytics_limit),
            ],
            BuildCache(db, ctx.clock, b.cache_ttl_h),
            ctx.clock,
            min_games=b.min_games,
            timeout_s=b.timeout_s,
            enabled=lambda name: bool(getattr(ctx.settings.builds.sources, name, False)),
        )
        # ARAM (AJ-25): Lolalytics -> OP.GG, sem rota, cache separado (fonte `nome:aram`).
        aram_chain = BuildChain(
            [
                LolalyticsProvider(client, static, lolalytics_limit, mode="aram"),
                OpggMcpProvider(static, opgg_call, mode="aram"),
            ],
            BuildCache(db, ctx.clock, b.cache_ttl_h),
            ctx.clock,
            min_games=b.min_games,
            timeout_s=b.timeout_s,
            enabled=lambda name: bool(getattr(ctx.settings.builds.sources, name, False)),
            mode="aram",
        )
        builds = Builds(ctx, chain, static, aram_chain)
        arena = ArenaData(
            LolalyticsArena(client, static, lolalytics_limit),
            ctx.clock,
            lambda: ctx.settings.builds.cache_ttl_h,
            b.timeout_s,
        )
        matchup_chain = MatchupChain(
            [
                LolalyticsMatchupProvider(
                    client, static, lolalytics_limit, settings.matchup.lolalytics_host
                ),
                OpggMatchupProvider(static, opgg_call),
                MobalyticsMatchupProvider(client, static, mobalytics_limit),
            ],
            MatchupCache(db, ctx.clock, settings.matchup.cache_ttl_h),
            ctx.clock,
            lambda: ctx.settings,
            general=lambda c, p, t: builds.get(c, p, tier=t),
            static=static,
        )
        priors = LanePriors(
            static,
            ctx.clock,
            lambda: ctx.settings,
            db=db,
            call_tool=opgg_call,
            client=client,
            lolalytics_limiter=lolalytics_limit,
        )
        core = build_core(
            ctx,
            token=token,
            connector=LcuConnector(watch, settings.lcu),
            chain=chain,
            static=static,
            db=db,
            matchup_chain=matchup_chain,
            priors=priors,
            replay=player,
            aram_chain=aram_chain,
            arena=arena,
        )
        await core.registry.load()

        async def start_advisor() -> None:
            # Com chave, importa o SDK da Anthropic (lento) depois que a API ja responde.
            await core.advisor.configure()
            await core.advisor.check_model()

        async def watch_shutdown() -> None:
            await shutdown.wait()
            get_logger(__name__).info("daemon.shutdown_event")
            core.request_stop("evento nomeado")

        watcher = asyncio.create_task(watch_shutdown())
        advisor_task = asyncio.create_task(start_advisor())
        try:
            await run_daemon(core, create_app(core), sock)
        finally:
            watcher.cancel()
            advisor_task.cancel()


def cmd_run(args: argparse.Namespace, paths: Paths) -> int:
    try:
        settings = load_settings(paths.config)
    except MigrationError as e:
        print(f"falha na migracao da config: {e}", file=sys.stderr)
        return EXIT_MIGRATION
    except ConfigError as e:
        print(f"config invalida: {e}", file=sys.stderr)
        return EXIT_CONFIG
    if args.port:
        settings = settings.model_copy(
            update={"api": settings.api.model_copy(update={"port": args.port})}
        )
    configure_logging(
        args.log_level or settings.logging.level,
        paths.logs,
        console=sys.stderr is not None,
        max_file_mb=settings.logging.max_file_mb,
        retention_files=settings.logging.retention_files,
    )
    log = get_logger(__name__)
    lock = InstanceLock()
    if not lock.acquire():
        log.info("daemon.already_running")
        return EXIT_OK
    from draftsage.api.bootstrap import NoFreePort, bind_socket

    try:
        sock = bind_socket(settings.api.port, settings.api.port_range)
    except NoFreePort as e:
        log.error("daemon.no_free_port", error=str(e))
        lock.release()
        return EXIT_NO_PORT
    shutdown = ShutdownEvent()
    tray = None
    try:
        token = load_or_create_token(paths.token)
        log.info(
            "daemon.start",
            version=__version__,
            data_dir=str(paths.root),
            idle=args.idle,
            replay=args.replay,
        )
        if frozen():
            autostart.sync(settings.system.autostart)
        if frozen() and not args.no_tray:
            from draftsage.launcher.tray import Tray

            tray = Tray(paths, sock.getsockname()[1], lambda: settings.system.mode)
            tray.start()
        asyncio.run(_serve(settings, paths, shutdown, token, sock, args if args.replay else None))
        log.info("daemon.stopped")
        return EXIT_OK
    except DbMigrationError as e:
        log.error("daemon.db_migration_failed", error=str(e))
        return EXIT_MIGRATION
    except KeyboardInterrupt:
        return EXIT_OK
    finally:
        if tray is not None:
            tray.stop()
        remove_bridge(paths.bridge)
        sock.close()
        shutdown.close()
        lock.release()


def cmd_config(args: argparse.Namespace, paths: Paths) -> int:
    try:
        if args.config_cmd == "get":
            data = load_settings(paths.config).model_dump(mode="json")
            value = _lookup(data, args.key) if args.key else data
            print(json.dumps(value, ensure_ascii=False, indent=2))
        else:
            set_user_value(paths.config, args.key, _parse_value(args.value))
    except KeyError as e:
        print(f"chave desconhecida: {e.args[0]}", file=sys.stderr)
        return EXIT_USAGE
    except MigrationError as e:
        print(f"falha na migracao da config: {e}", file=sys.stderr)
        return EXIT_MIGRATION
    except ConfigError as e:
        print(f"config invalida: {e}", file=sys.stderr)
        return EXIT_CONFIG
    return EXIT_OK


def cmd_stop(timeout: float) -> int:
    if not signal_shutdown():
        return EXIT_OK
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not instance_running():
            return EXIT_OK
        time.sleep(0.25)
    print("o daemon nao saiu a tempo", file=sys.stderr)
    return EXIT_ERROR


def cmd_self_test(paths: Paths) -> int:
    """Teste de importacao do executavel empacotado (spec 04 secao 9)."""
    import ssl

    import anthropic
    import keyring
    import mcp
    import uvicorn.protocols.websockets.websockets_sansio_impl  # noqa: F401

    from draftsage.api.app import create_app  # noqa: F401
    from draftsage.launcher.tray import ICON_FILE
    from draftsage.lcu.session import RIOTGAMES_PEM
    from draftsage.storage.db import MIGRATIONS_DIR

    load_settings(None)
    ssl.create_default_context(cafile=str(RIOTGAMES_PEM))
    checks = {
        "riotgames.pem": RIOTGAMES_PEM.is_file(),
        "migrations": any(MIGRATIONS_DIR.glob("*.sql")),
        "icon.ico": ICON_FILE.is_file(),
        "keyring": "Windows" in type(keyring.get_keyring()).__module__,
    }
    print(f"draftsage {__version__} anthropic {anthropic.__version__} mcp {mcp.__name__}")
    for name, ok in checks.items():
        print(f"{name}: {'ok' if ok else 'FALHOU'}")
    return EXIT_OK if all(checks.values()) else EXIT_ERROR


def cmd_launcher(args: argparse.Namespace, paths: Paths) -> int:
    from draftsage.launcher import activation, user_setup

    try:
        if args.cmd == "activate":
            return activation.activate(paths)
        if args.cmd == "deactivate":
            return activation.deactivate(paths)
        if args.cmd == "setup-user":
            return user_setup.setup_user(
                paths, args.mode, args.sources == "on", args.autostart == "on"
            )
        if args.cmd == "pengu-install":
            return user_setup.pengu_install(paths, load_settings(paths.config))
        if args.cmd == "pengu-uninstall":
            user_setup.pengu_uninstall(load_settings(paths.config))
            return EXIT_OK
        if args.cmd == "uninstall-cleanup":
            return user_setup.uninstall_cleanup(paths, args.purge)
        if args.cmd == "autostart":
            on = args.state == "on"
            set_user_value(paths.config, "system.autostart", on)
            autostart.sync(on)
            return EXIT_OK
    except MigrationError as e:
        print(f"falha na migracao da config: {e}", file=sys.stderr)
        return EXIT_MIGRATION
    except ConfigError as e:
        print(f"config invalida: {e}", file=sys.stderr)
        return EXIT_CONFIG
    return EXIT_USAGE


def main(argv: list[str] | None = None) -> int:
    if argv is None and frozen() and len(sys.argv) == 1:
        argv = ["run", "--idle"]
    args = build_parser().parse_args(argv)
    paths = _paths(args)
    if args.cmd == "run":
        return cmd_run(args, paths)
    if args.cmd == "print-token":
        print(load_or_create_token(paths.token))
        return EXIT_OK
    if args.cmd == "rotate-token":
        rotate_token(paths)
        print("token rotacionado")
        return EXIT_OK
    if args.cmd == "config":
        return cmd_config(args, paths)
    if args.cmd == "secrets":
        removed = clear_anthropic_key()
        print("chave removida" if removed else "nenhuma chave salva")
        return EXIT_OK
    if args.cmd == "stop":
        return cmd_stop(args.timeout)
    if args.cmd == "self-test":
        return cmd_self_test(paths)
    return cmd_launcher(args, paths)


if __name__ == "__main__":
    sys.exit(main())
