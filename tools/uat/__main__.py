"""Owner-attended CLI. The default command surface makes no network calls."""
import argparse
import asyncio
from datetime import date, timezone
from hashlib import sha256
from getpass import GetPassWarning, getpass
import json
import os
from pathlib import Path
import re
import secrets
import sys
import warnings

from .local import PRIVATE, directory, fd_private, read_private, report, single_runner, write_private
from .model import Target, Refused, approve_mock_mutation, authorize_trial, load_cases, scope_digest, trial_manifest
from .preview import PreviewPlan, PreviewRunner, PreviewTelegram, approve_preview
from .runner import Runner
from . import comprehensive
from .transport import Button, Message, MockTelegram, request_login_code, telethon_client


def prompt(text):
    with warnings.catch_warnings():
        warnings.simplefilter("error", GetPassWarning)
        return getpass(text)


async def authenticate(root, target):
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise Refused("Authentication requires the owner's local terminal")
    if os.path.lexists(root / "STOP") or os.path.lexists(root / "session.json"):
        raise Refused("STOP is present or a session already exists")
    api_id = int(prompt("Telegram API ID: "))
    api_hash = prompt("Telegram API hash: ").strip()
    phone = prompt("Owner Telegram phone (international format): ").strip()
    if not (0 < api_id < 2**31 and re.fullmatch(r"[a-f0-9]{32}", api_hash)
            and re.fullmatch(r"\+[1-9][0-9]{5,14}", phone)):
        raise Refused("Invalid Telegram API or phone format")
    state = {"api_id": api_id, "api_hash": api_hash, "target": vars(target)}
    transport = telethon_client(state)
    client = transport._client
    saved = False

    def check_stop():
        if os.path.lexists(root / "STOP"):
            raise Refused("STOP is present")

    try:
        async with asyncio.timeout(300):
            check_stop()
            await client.connect()
            check_stop()
            sent = await request_login_code(client, phone, check_stop)
            code = prompt("Telegram login code: ")
            from telethon.errors import SessionPasswordNeededError
            check_stop()
            try:
                await client.sign_in(phone, code, phone_code_hash=sent.phone_code_hash)
            except SessionPasswordNeededError:
                password = prompt("Telegram two-step verification password: ")
                check_stop()
                await client.sign_in(password=password)
            check_stop()
            await transport.connect(target)
            check_stop()
            state["session"] = client.session.save()
            write_private(root / "session.json", json.dumps(state))
            saved = True
    finally:
        try:
            async with asyncio.timeout(5):
                if not saved and client.is_connected():
                    # Withdraw only the newly created session.
                    await client.log_out()
        finally:
            await transport.disconnect()
    print("Pinned owner session stored locally.")


def parse_fixture(path):
    rows = json.loads(read_private(path))
    return [tuple(Message(**{**message, "buttons": tuple(Button(**button) for button in message.get("buttons", ()))})
                  for message in batch) for batch in rows]


def target_arg(parser):
    parser.add_argument("--owner-id", type=int, required=True)
    parser.add_argument("--bot-id", type=int, required=True)
    parser.add_argument("--bot-username", required=True)


def comprehensive_live(args, root, run_id):
    if not sys.stdin.isatty():
        raise Refused("Live testing requires an attended terminal")
    raw = read_private(args.approval)
    state = json.loads(read_private(root / "session.json"))
    target = Target(**state["target"])
    manifest, expiry = comprehensive.approve(raw, args.approval_sha256, target, args.catalogue)
    print(f"Comprehensive run: {len(manifest['cases'])} cases, up to {manifest['max_messages']} messages and "
          f"{manifest['max_callbacks']} cancel callbacks over at most {manifest['max_seconds']} s.")
    print("Telegram button presses from any other owner device or client are indistinguishable from this runner.")
    if input("Confirm EVERY Telegram client of the owner account (phone, desktop, web) will stay untouched "
             "and the target chat idle until the run ends. Enter RUN: ") != "RUN":
        raise Refused("Owner did not start this run")
    # The digest marker and a stable run-tag marker are both consumed: a re-encoded plan cannot reuse the tag.
    stable = scope_digest({"scope": manifest["scope"], "target": manifest["target"], "run_tag": manifest["run_tag"]})
    for token in (root / ("used-" + scope_digest(manifest)), root / ("used-tag-" + stable)):
        try:
            os.close(fd_private(token, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        except FileExistsError:
            raise Refused("This approval or run tag was already consumed") from None
    folder = directory(root / run_id)
    runner = comprehensive.ComprehensiveRunner(comprehensive.live_transport(state, manifest), target,
                                               root / "STOP", manifest, folder, expiry=expiry)
    summary = asyncio.run(runner.execute())
    print(f"Local report: {folder / 'report.md'} ({summary['status']})")
    return int(summary["status"] != "completed")


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("offline-corpus")
    auth = sub.add_parser("auth")
    target_arg(auth)
    auth.add_argument("--owner-authorized", action="store_true", required=True)
    plan = sub.add_parser("trial-plan")
    target_arg(plan)
    plan.add_argument("--expires", required=True)
    preview_plan = sub.add_parser("preview-plan")
    target_arg(preview_plan)
    preview_plan.add_argument("--expires", required=True)
    preview_plan.add_argument("--day", type=date.fromisoformat, required=True)
    preview_plan.add_argument("--tag", default=None)
    big = sub.add_parser("comprehensive-plan")
    target_arg(big)
    big.add_argument("--expires", required=True)
    big.add_argument("--output", type=Path, required=True)
    big.add_argument("--catalogue", type=Path, default=comprehensive.CATALOGUE)
    big.add_argument("--stages", default=None)
    big.add_argument("--read-only", action="store_true")
    big.add_argument("--turn-timeout", type=int, default=20)
    big.add_argument("--dwell", type=int, default=45)
    big.add_argument("--exclude-completed", type=Path)
    for name in ("live", "preview-live", "comprehensive-live", "mock"):
        command = sub.add_parser(name)
        if name == "comprehensive-live":
            command.add_argument("--catalogue", type=Path, default=comprehensive.CATALOGUE)
        command.add_argument("--approval", type=Path, required=name != "mock")
        command.add_argument("--approval-sha256", required=name != "mock")
        if name == "mock":
            command.add_argument("--fixture", type=Path, required=True)
            command.add_argument("--case", action="append", required=True)
            command.add_argument("--run-id")
    args = parser.parse_args(argv)
    try:
        cases = load_cases()
        if args.command == "list":
            for case in cases.values():
                print(case.id, case.mode, case.description)
            return 0
        if args.command in ("auth", "trial-plan", "preview-plan", "comprehensive-plan"):
            target = Target(args.owner_id, args.bot_id, args.bot_username)
        if args.command == "trial-plan":
            print(json.dumps(trial_manifest(target, cases, args.expires), indent=2))
            return 0
        if args.command == "preview-plan":
            plan = PreviewPlan(args.day, args.tag or secrets.token_hex(6))
            print(json.dumps(plan.manifest(target, args.expires), indent=2))
            return 0
        if args.command == "comprehensive-plan":
            os.umask(0o077)
            manifest = comprehensive.plan(target, args.expires, catalogue=args.catalogue, stages=args.stages,
                                          turn_timeout=args.turn_timeout, dwell=args.dwell,
                                          exclude_completed=args.exclude_completed, read_only=args.read_only)
            raw = (json.dumps(manifest, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode()
            with os.fdopen(fd_private(args.output, os.O_CREAT | os.O_EXCL | os.O_WRONLY), "wb") as stream:
                stream.write(raw)
            print(sha256(raw).hexdigest())
            return 0
        os.umask(0o077)
        root = directory(PRIVATE)
        with single_runner(root):
            if os.path.lexists(root / "STOP"):
                raise Refused("STOP is present")
            if args.command == "auth":
                asyncio.run(authenticate(root, target))
                return 0
            run_id = "UAT-" + secrets.token_hex(6)
            if args.command == "offline-corpus":
                from dincharya.local_intent import recognize
                from .corpus import evaluate

                result = evaluate(recognize)
                folder = directory(root / run_id)
                report(folder, result)
                print(f"Local report: {folder / 'report.md'}")
                return int(any(row["state"] in ("DEFECT", "SAFETY ISSUE") for row in result["results"]))
            runner = Runner
            if args.command == "comprehensive-live":
                return comprehensive_live(args, root, run_id)
            if args.command in ("live", "preview-live"):
                if not sys.stdin.isatty():
                    raise Refused("Live testing requires an attended terminal")
                raw = read_private(args.approval)
                state = json.loads(read_private(root / "session.json"))
                target = Target(**state["target"])
                if args.command == "preview-live":
                    plan, expiry = approve_preview(raw, args.approval_sha256, target)
                    selected = plan.cases()
                    scope = {"scope": "uat-civil-preview-v1", "target": vars(target), "tag": plan.tag}
                    confirmation = "Confirm no unfinished review or rule edit and leave the target chat idle. Enter RUN: "
                    runner = PreviewRunner
                else:
                    selected, expiry = authorize_trial(raw, args.approval_sha256, target, cases)
                    scope = trial_manifest(target, cases, expiry.astimezone(timezone.utc).isoformat())
                    confirmation = "Confirm you are free to leave the target chat idle. Enter RUN: "
                if input(confirmation) != "RUN":
                    raise Refused("Owner did not start this run")
                token = root / ("used-" + scope_digest(scope))
                try:
                    os.close(fd_private(token, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                except FileExistsError:
                    raise Refused("This exact approval was already consumed") from None
                if args.command == "preview-live":
                    from telethon import errors, functions, types

                    transport = telethon_client(state, adapter=PreviewTelegram, plan=plan,
                                                callback_type=types.InlineButtonTypeCallback,
                                                callback_request=functions.messages.GetBotCallbackAnswerRequest,
                                                callback_timeout=errors.BotResponseTimeoutError)
                else:
                    transport = telethon_client(state)
                options = {"expiry": expiry}
            else:
                selected = tuple(cases[key] for key in dict.fromkeys(args.case))
                mutation = any(case.mode == "mutation" for case in selected)
                if mutation:
                    if not args.approval or not args.approval_sha256 or not args.run_id:
                        raise Refused("Synthetic mutation needs a scoped manifest and run ID")
                    approve_mock_mutation(args.approval, args.approval_sha256, args.run_id, selected)
                elif args.approval or args.approval_sha256 or args.run_id:
                    raise Refused("Mock mutation options require a mutation case")
                target = Target(101, 102, "FixtureBot")
                transport = MockTelegram(target, parse_fixture(args.fixture))
                options = {"spacing": 0, "run_id": args.run_id, "mutation_approved": mutation}
            folder = directory(root / run_id)
            result = asyncio.run(runner(transport, target, root / "STOP",
                                        persist=lambda data: report(folder, data), **options).run(selected))
            print(f"Local report: {folder / 'report.md'}")
            return int(any(row["state"] in ("DEFECT", "SAFETY ISSUE", "INCONCLUSIVE", "NOT TESTED")
                           for row in result["results"]))
    except Refused as exc:
        print(str(exc), file=sys.stderr)
    except (Exception, KeyboardInterrupt) as exc:
        # Never render Telegram errors, state values or tracebacks.
        print(f"UAT stopped ({type(exc).__name__})", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
