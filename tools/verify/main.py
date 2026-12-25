"""Standalone, read-only BEA verifier. Run with python -I -B main.py --help."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

VERSION = "0.1.0-exp1"
FORMAT = "BEA-g1-exp1"
KEYS = set("""actor algorithm approval artifact at budget command detail effect epoch event format host
input input_hash origin output output_hash parent phase plan plugin_version policy prev project provider
request root schema scope segment seq session state state_hash status step version""".split())
FILES = ("chain.jsonl", "manifest.json", "lock.json", "initial.json", "state.json",
         "receipts.jsonl", "events.jsonl")
TERMINAL = {"COMMIT", "DENY", "FAIL", "REPLAY", "ABORT", "REVIEW"}
DRAFT = "scene/draft/ball"
START = {"phase": "READY", "speed": 1, "total_hits": 0, "v": 0, "x": 0}
CHECKS = ("format", "continuity", "previous_hash", "body_hash", "content_hash", "phase_order",
          "authority", "state_version", "exports", "checkpoint", "unchanged")


def enc(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(enc(value))


def same(a, b):
    return enc(a) == enc(b)  # True must never match integer 1.


def identifier(value):
    return type(value) is str and re.fullmatch(r"[a-zA-Z0-9_.-]{1,96}", value) is not None


def valid_input(value):
    if type(value) is not dict or set(value) != {"args", "key", "expected_version", "command"}:
        return False
    args = value["args"]
    if type(args) is not dict or set(args) != {"speed", "target"}:
        return False
    target = args["target"]
    return (identifier(value["key"]) and type(value["expected_version"]) is int
            and value["expected_version"] >= 0 and type(args["speed"]) is int
            and 1 <= args["speed"] <= 1000000 and type(target) is str and len(target) <= 192
            and all(identifier(x) and x not in {".", ".."} for x in target.split("/")))


def invalid(*_):
    raise ValueError("not a canonical integer")


def integer(text):
    value = int(text)
    return value if -(1 << 63) <= value < (1 << 63) else invalid()


def pairs(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate key")
    return result


def decode(data):
    value = json.loads(data.decode("utf8"), parse_int=integer, parse_float=invalid,
                       parse_constant=invalid, object_pairs_hook=pairs)
    if enc(value) != data:
        raise ValueError("noncanonical JSON")
    return value


def records(data):
    if not data:
        return []
    if not data.endswith(b"\n") or b"\r" in data:
        raise ValueError("record boundary")
    return [decode(row) for row in data[:-1].split(b"\n")]


def read(file):
    if file.is_symlink() or getattr(file, "is_junction", lambda: False)():
        raise ValueError("indirection")
    if not file.is_file() or file.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("attachment size or type")
    with file.open("rb") as handle:
        return handle.read(64 * 1024 * 1024 + 1)


class Problem(Exception):
    def __init__(self, code, check, position):
        self.info = {"code": code, "check": check, "position": position}
        super().__init__(code)


def expected_receipt(b):
    original = b["phase"] == "REPLAY"
    ref = b["origin"] if original else b["seq"] if b["phase"] == "COMMIT" else None
    result_version = b["detail"]["original_version"] if original else b["version"]
    return dict(kind="receipt", request=b["request"], root=b["root"], parent=b["parent"],
                status=b["status"], phase=b["phase"], version=b["version"], audit_ref=b["seq"],
                commit_ref=ref, original_request=b["detail"].get("original_request"),
                result_version=result_version, result=b["output"])


class Audit:
    def __init__(self):
        self.report = dict(verifier=VERSION, format="unknown", internal="unknown",
                           checks=dict.fromkeys(CHECKS, "unknown"), checkpoint_coverage="unknown",
                           tail_coverage="unknown", unresolved="unknown", missing_attachments=[],
                           first_error=None, business_replay="unknown", external_effects="unknown",
                           input_files_unchanged="unknown", records_checked=0)
        self.pos = "bundle"
        self.session = self.loading = self.grant = None
        self.ready = self.subscribed = False
        self.active, self.delivered = set(), set()
        self.pending, self.accepted, self.results, self.review = {}, {}, {}, {}
        self.receipts, self.events, self.hashes = [], [], []
        self.state, self.version = START.copy(), 7
        self.redacted = []
        self.budgets = {}
        self.project = None

    def need(self, predicate, code, check="phase_order"):
        if not predicate:
            raise Problem(code, check, self.pos)

    def verify_vector(self, raw):
        self.pos = 1
        if raw.startswith(b"BEA-d1|"):
            self.report["format"] = "BEA-d1"
            self.need(len(raw) == 279 and raw[-1:] == b"\n" and b"\r" not in raw, "D1_BYTES", "format")
            body, tag = raw[:-1].rsplit(b"|", 1)
            expected = ["BEA-d1", "sha256", "demo/1", "1", "0" * 64, "s1", "tester", "linux-cli",
                        "draft-v1", "-", "-", "-", "OPEN", "-", "-", "-", "-", "-", "-", "-",
                        "OK", "7", "1", sha(b"7|1")]
            self.need(body.decode("ascii").split("|") == expected, "D1_FIELDS", "format")
            self.need(sha(body) == tag.decode() == "5e34cc224004c712ed84a9f64b9ad035d2b40e888e483350d70497e165381c85"
                      and sha(raw) == "8a88d92332a97f89566a8bab23cb6668743fdb9a0eff8975617d9878bd7632ce",
                      "D1_DIGEST", "body_hash")
        else:
            self.report["format"] = FORMAT
            row, = records(raw)
            b = row["body"]
            self.need(set(b) == KEYS and b["format"] == FORMAT and b["seq"] == 1 and
                      b["prev"] == "0" * 64 and b["state"] == {"counter": 42}, "G1_FIELDS", "format")
            self.need(row["hash"] == digest(b) and b["state_hash"] == digest(b["state"]) and
                      sha(raw) == "aa47e4fa38154eb8387e504d37b82487b146d20fda9546515b6ce2842e306d77",
                      "G1_DIGEST", "body_hash")
        self.report["checks"].update(format="pass", body_hash="pass")
        self.report.update(internal="consistent", records_checked=1, bytes=len(raw), file_sha256=sha(raw))

    def config(self, files):
        self.pos = "manifest.json"
        manifest = decode(files[self.pos])
        self.need(set(manifest) == {"format", "initial", "policy", "plugins"}
                  and manifest["format"] == "BE-plan-exp1" and manifest["policy"] == "draft-v1"
                  and type(manifest["plugins"]) is list and 1 <= len(manifest["plugins"]) <= 16,
                  "MANIFEST_FORMAT", "format")
        limits = {"speed": {"min": 1, "max": 1000000}}
        for p in manifest["plugins"]:
            self.need(set(p) == {"id", "commands", "contract", "version", "isolation", "mode",
                                 "optional", "permissions", "required", "requires"}
                      and identifier(p["id"]) and p["contract"] == "1.x" and p["version"] == "0.1.0"
                      and type(p["required"]) is bool and type(p["commands"]) is list
                      and 1 <= len(p["commands"]) <= 16 and all(type(p[k]) is list for k in
                      ("requires", "permissions", "optional")), "MANIFEST_PROVIDER", "format")
            for cmd in p["commands"]:
                self.need(set(cmd) == {"name", "input", "output", "schema", "topic",
                                       "action", "effect", "timeout_ms"}
                          and cmd["action"] == "state.write" and cmd["effect"] in {"local", "simulated"}
                          and cmd["schema"] == "scalar-patch@1"
                          and same(cmd["input"], limits) and same(cmd["output"], limits)
                          and type(cmd["timeout_ms"]) is int and 0 < cmd["timeout_ms"] <= 5000
                          and all(re.fullmatch(r"[a-zA-Z0-9_.-]{1,96}@1", cmd[k]) for k in ("name", "topic")),
                          "MANIFEST_SCHEMA", "format")
        self.providers = {p["id"]: p for p in manifest["plugins"]}
        self.commands = {c["name"]: (p, c) for p in manifest["plugins"] for c in p["commands"]}
        self.need(len(self.providers) == len(manifest["plugins"]) and
                  len(self.commands) == sum(len(p["commands"]) for p in manifest["plugins"]),
                  "AMBIGUOUS_MANIFEST", "authority")
        self.pos = "lock.json"
        self.lock = decode(files[self.pos])
        resolved = dict(manifest=manifest, artifacts=self.lock["artifacts"],
                        target=self.lock["target"], order=self.lock["order"])
        self.need(set(self.lock) == {"format", "target", "manifest_hash", "project_plan", "order",
                                    "artifacts", "policy", "source"} and self.lock["source"] == "test-local"
                  and self.lock["format"] == "BE-lock-exp1" and self.lock["target"] == "windows-x86_64"
                  and self.lock["manifest_hash"] == digest(manifest) and
                  self.lock["project_plan"] == digest(resolved) and self.lock["policy"] == "draft-v1",
                  "PLAN_DIGEST", "authority")
        seen = set()
        for provider in self.lock["order"]:
            p = self.providers[provider]
            self.need(set(p["requires"]) <= seen and provider not in seen and
                      p["mode"] == "process" and p["isolation"] == "appcontainer-no-capabilities" and
                      re.fullmatch("[0-9a-f]{64}", self.lock["artifacts"][provider]),
                      "PROVIDER_LOCK", "authority")
            seen.add(provider)
        self.need(seen == set(self.providers) == set(self.lock["artifacts"]), "PROVIDER_SET", "authority")
        self.pos = "initial.json"
        self.need(same(manifest["initial"], decode(files[self.pos])) and
                  same(manifest["initial"], {"version": 7, "state": START}), "INITIAL_STATE", "state_version")

    def structural(self, raw):
        try:
            row = decode(raw)
        except (ValueError, UnicodeError, RecursionError):
            raise Problem("NONCANONICAL", "format", self.pos) from None
        self.need(type(row) is dict and set(row) == {"body", "hash"} and
                  type(row["body"]) is dict and set(row["body"]) == KEYS, "ENVELOPE", "format")
        b = row["body"]
        self.report["format"] = b["format"] if b["format"] == FORMAT else "unknown"
        self.need(b["format"] == FORMAT and b["algorithm"] == "sha256", "UNSUPPORTED_FORMAT", "format")
        self.need(all(type(b[k]) is int for k in ("seq", "segment", "version", "epoch", "at"))
                  and type(b["detail"]) is dict and b["step"] is None, "TYPE", "format")
        if self.pos == 1:
            self.project = b["project"]
        self.need(b["seq"] == self.pos and b["project"] == self.project and b["segment"] == 1
                  and re.fullmatch("[a-f0-9]{32}", self.project), "SEQUENCE", "continuity")
        self.need(b["prev"] == (self.hashes[-1] if self.hashes else "0" * 64), "PREVIOUS_HASH", "previous_hash")
        self.need(row["hash"] == digest(b), "BODY_HASH", "body_hash")
        for field in ("input", "output", "state"):
            if field == "input" and b["detail"].get("redacted") is True:
                self.need(b["input"] is None and re.fullmatch("[0-9a-f]{64}", b["input_hash"]),
                          "REDACTION", "content_hash")
                self.redacted.append(b["seq"])
                continue
            expected = None if b[field] is None else digest(b[field])
            self.need(b[field + "_hash"] == expected, "CONTENT_HASH", "content_hash")
        self.hashes.append(row["hash"])
        return b

    def change_authority(self, b):
        a = b["detail"]["grant"]
        previous = self.grant
        self.need(set(a) == {"issuer", "subject", "policy", "plan", "project", "artifacts", "commands",
                            "rights", "epoch", "enabled", "issued", "expires", "subscribe", "read", "ref"}
                  and all(type(a[k]) is int for k in ("issued", "expires", "epoch"))
                  and all(type(a[k]) is bool for k in ("enabled", "subscribe", "read"))
                  and b["actor"] == a["issuer"] == "deployment-owner" and a["subject"] == "test-operator"
                  and a["policy"] == b["policy"] and a["plan"] == b["plan"]
                  and a["project"] == self.project and a["artifacts"] == self.lock["artifacts"]
                  and a["epoch"] == b["epoch"] == (1 if previous is None else previous["epoch"] + 1)
                  and a["ref"] == b["approval"] and a["commands"] == sorted(self.commands)
                  and set(a["rights"]) <= {"state.write:" + DRAFT}, "GRANT_BINDING", "authority")
        if b["phase"] == "GRANT":
            material = {k: v for k, v in a.items() if k != "ref"}
            self.need(not self.session and a["enabled"] is True and a["ref"] == digest(material)
                      and 0 < a["expires"] - a["issued"] <= 3600000, "GRANT", "authority")
        else:
            self.need(previous and same(a, {**previous, "epoch": previous["epoch"] + 1, "enabled": False}),
                      "REVOCATION", "authority")
        self.grant = a

    def authorized(self, b):
        a = self.grant
        self.need(a and a["enabled"] is True and a["ref"] == b["approval"]
                  and a["epoch"] == b["epoch"] and a["issued"] <= b["at"] < a["expires"],
                  "AUTHORIZATION", "authority")

    def binding(self, b):
        provider = self.providers[b["provider"]]
        self.need(b["artifact"] == self.lock["artifacts"][provider["id"]]
                  and b["plugin_version"] == provider["version"], "ARTIFACT", "authority")
        return provider

    def valid_action(self, b):
        self.authorized(b)
        p, c = self.commands[b["command"]]
        r = b["input"]
        self.need(r is not None and p == self.binding(b) and p["id"] in self.active and
                  b["command"] == r["command"] and b["schema"] == c["schema"] == "scalar-patch@1"
                  and b["scope"] == r["args"]["target"] == DRAFT and
                  "state.write:" + DRAFT in p["permissions"] and
                  "state.write:" + DRAFT in self.grant["rights"] and b["command"] in self.grant["commands"]
                  and "state.write:" + DRAFT in self.limits["allowed"]
                  and "state.write:" + DRAFT in self.limits["ceiling"],
                  "ACTION_SCOPE", "authority")
        self.need(valid_input(r), "INPUT_SCHEMA")
        self.need(b["effect"] == (None if c["effect"] == "local" else "sim-" + b["request"]), "EFFECT")
        return c

    def request(self, b):
        phase, rid, parent, root = (b[k] for k in ("phase", "request", "parent", "root"))
        self.need(identifier(rid) and identifier(root) and (parent is None or identifier(parent))
                  and (type(b["input"]) is dict or (b["input"] is None and
                       b["detail"].get("redacted") is True)), "REQUEST_TYPE", "format")
        budget = b["budget"]
        self.need(type(budget) is dict and set(budget) == {"calls", "bytes", "deadline", "depth"}
                  and all(type(n) is int and n >= 0 for n in budget.values()), "BUDGET")
        self.need(self.ready and (phase in {"ABORT", "REVIEW"} or self.session == b["session"]), "NOT_READY")
        if phase == "ACCEPT":
            self.need(rid == "q" + str(self.pos) and rid not in self.accepted and b["status"] == "ACCEPTED",
                      "ACCEPT_ORDER")
            self.need(b["detail"]["identity"] == "bound-session", "IDENTITY", "authority")
            if parent is None:
                self.need(root == rid and budget["depth"] == 0 and b["actor"] == "test-operator", "ROOT_ID")
                self.need(budget["calls"] == max(0, self.limits["calls"] - 1)
                          and budget["bytes"] <= self.limits["bytes"]
                          and budget["deadline"] <= b["at"] + self.limits["ms"], "INITIAL_BUDGET")
            else:
                source = self.accepted.get(parent)
                self.need(source and root == source["root"] and budget["depth"] == source["budget"]["depth"] + 1
                          and b["actor"] in {"plugin-" + source["provider"], "test-operator"}, "PARENT_ID")
                if b["actor"] == "test-operator":
                    event = next((e for e in self.events if e["request"] == parent), None)
                    self.need(event and event["id"] in self.delivered and self.subscribed
                              and source["epoch"] == b["epoch"] and source["approval"] == b["approval"],
                              "EVENT_AUTHORITY", "authority")
                else:
                    self.need(parent in self.pending and self.pending[parent]["phase"] == "INTENT",
                              "PARENT_LIFETIME")
            self.pending[rid] = self.accepted[rid] = b
        else:
            p = self.pending.get(rid)
            self.need(p and all(same(p[k], b[k]) for k in ("actor", "input_hash", "command", "provider",
                      "artifact", "plugin_version", "schema", "scope", "plan", "parent", "root", "effect")),
                      "REQUEST_LINK")
            intended = p["phase"] == "INTENT"
            self.need((not intended and phase in {"DENY", "REPLAY", "INTENT", "ABORT"}) or
                      (intended and phase in {"COMMIT", "FAIL", "ABORT", "REVIEW"}), "PHASE_ORDER")
            key = (self.project, b["actor"], b["command"], (b["input"] or {}).get("key"))
            original = self.results.get(key)
            if phase in {"INTENT", "COMMIT", "REPLAY"}:
                command = self.valid_action(b)
                if parent is not None:
                    self.need(self.accepted[parent]["scope"] == b["scope"], "DELEGATION", "authority")
            if phase in {"INTENT", "COMMIT"}:
                self.need(not original and key not in self.review and
                          b["input"]["expected_version"] == self.version, "SECOND_EFFECT", "state_version")
            if phase == "INTENT":
                self.need(b["status"] == "DURABLE", "INTENT_STATUS")
                self.pending[rid] = b
            elif phase == "COMMIT":
                self.need(b["status"] == "OK" and b["effect"] is None, "COMMIT_STATUS")
                patch = {"speed": b["input"]["args"]["speed"]}
                self.need(same(patch, b["output"]), "RESULT_MISMATCH", "state_version")
                self.state.update(patch)
                self.version += 1
                event = dict(id="e" + str(self.pos), request=rid, root=root, schema="notice@1",
                             seq=self.pos, step=None, topic=command["topic"])
                self.need(same(b["event"], event), "COMMIT_EVENT")
                self.events.append(event)
                self.results[key] = b
            elif phase == "REPLAY":
                self.need(original and self.grant["read"] and self.limits["read"] and b["status"] == "REPLAYED" and
                          b["origin"] == original["seq"] and b["input_hash"] == original["input_hash"]
                          and b["detail"]["original_request"] == original["request"]
                          and b["detail"]["original_version"] == original["version"]
                          and same(original["output"], b["output"]), "REPLAY_LINK")
            elif phase == "DENY":
                code = b["status"]
                self.need(code in {"SCOPE_DENIED", "CHILD_SCOPE_DENIED", "INVALID_INPUT", "SESSION_DENIED",
                          "APPROVAL_DENIED", "DECLARATION_DENIED", "UNKNOWN_COMMAND", "KEY_CONFLICT",
                          "VERSION_CONFLICT", "READ_DENIED", "TIME_LIMIT", "CALL_LIMIT", "DEPTH_LIMIT",
                          "RESOURCE_LIMIT", "PENDING_REVIEW", "IN_FLIGHT", "REVOKED", "AUTH_CHANGED",
                          "ARTIFACT_CHANGED", "MISSING_ARTIFACT", "PLAN_CHANGED", "EXPIRED", "NO_APPROVAL"}, "DENY_REASON")
                if code == "SCOPE_DENIED":
                    self.need("state.write:" + b["scope"] not in self.limits["allowed"], "FALSE_SCOPE_DENIAL")
                if code == "INVALID_INPUT":
                    self.need(not valid_input(b["input"]), "FALSE_INPUT_DENIAL")
                if code == "READ_DENIED":
                    self.need(not self.limits["read"] or not self.grant["read"], "FALSE_READ_DENIAL")
                if code == "PENDING_REVIEW":
                    self.need(key in self.review and b["origin"] == self.review[key]["seq"]
                              and b["input_hash"] == self.review[key]["input_hash"], "REVIEW_LINK")
                if code == "SESSION_DENIED":
                    self.need("state.write:" + b["scope"] not in self.limits["ceiling"], "FALSE_SESSION_DENIAL")
                if code == "APPROVAL_DENIED":
                    self.need("state.write:" + b["scope"] not in self.grant["rights"], "FALSE_APPROVAL_DENIAL")
                if code == "DECLARATION_DENIED":
                    self.need("state.write:" + b["scope"] not in self.binding(b)["permissions"], "FALSE_DECLARATION_DENIAL")
                if code == "CHILD_SCOPE_DENIED":
                    self.need(parent and self.accepted[parent]["scope"] != b["scope"], "FALSE_DELEGATION_DENIAL")
                if code == "KEY_CONFLICT":
                    target = original or self.review.get(key)
                    self.need(target and b["input_hash"] != target["input_hash"] and
                              b["origin"] == target["seq"], "KEY_LINK")
                if code == "VERSION_CONFLICT":
                    self.need(not original and b["input"]["expected_version"] != self.version, "VERSION_REASON")
            elif phase == "ABORT":
                self.need(b["status"] == ("ABORT_LOCAL" if intended else "ABORT_BEFORE_INTENT")
                          and b["detail"]["from"] == p["seq"] and (not intended or b["effect"] is None),
                          "UNSAFE_ABORT")
            elif phase == "REVIEW":
                self.need(b["effect"] and b["status"] == "PENDING_REVIEW", "MISSING_EFFECT")
                self.review[key] = b
            elif phase == "FAIL":
                self.need(b["status"] not in {"OK", "REPLAYED", "ACCEPTED", "DURABLE"}, "FALSE_SUCCESS")
            if phase in TERMINAL:
                del self.pending[rid]
                self.receipts.append(expected_receipt(b))
        if root in self.budgets:
            prev = self.budgets[root]
            self.need(all(budget[k] <= prev[k] for k in ("calls", "bytes", "deadline")), "BUDGET_RESET")
        self.budgets[root] = budget

    def transition(self, b):
        phase, provider = b["phase"], b["provider"]
        self.need(b["policy"] == "draft-v1" and (phase == "INIT" or b["plan"] == self.lock["project_plan"]),
                  "POLICY", "authority")
        self.need((self.pos == 1) == (phase == "INIT"), "FIRST_RECORD")
        self.need(phase in {"COMMIT", "REPLAY"} or b["output"] is None, "UNCOMMITTED_RESULT")
        self.need(phase in {"COMMIT", "DELIVER", "DUPLICATE"} or b["event"] is None, "UNCOMMITTED_EVENT")
        self.need((phase in TERMINAL | {"ACCEPT", "INTENT"}) == (b["request"] is not None), "REQUEST_PHASE")
        if phase == "INIT":
            self.need(same(b["detail"]["lock"], self.lock) and b["actor"] == "deployment-owner", "INIT_LOCK")
        elif phase in {"GRANT", "REVOKE"}:
            self.change_authority(b)
        elif phase == "ADMIN_DENY":
            self.need(b["status"] != "OK", "ADMIN_DENIAL")
        elif phase == "OPEN":
            self.need(not self.session and not self.pending and b["session"] == f"s{self.pos}", "SESSION_OPEN")
            self.session = b["session"]
            self.limits = b["detail"]["limits"]
            self.need(set(self.limits) == {"allowed", "ceiling", "read", "notifications",
                                          "calls", "depth", "bytes", "ms"}
                      and all(type(self.limits[k]) is bool for k in ("read", "notifications"))
                      and all(set(self.limits[k]) <= {"state.write:" + DRAFT} for k in ("allowed", "ceiling"))
                      and all(type(self.limits[k]) is int and 0 <= self.limits[k] <= cap
                              for k, cap in (("calls", 6), ("depth", 3), ("bytes", 32768), ("ms", 12000)))
                      and b["detail"]["offline"] is True, "SESSION_POLICY", "authority")
        elif phase == "SESSION_ABORT":
            self.need(self.session and not self.pending and b["detail"]["source_session"] == self.session,
                      "RECOVERY_LINK")
            self.clear()
        elif b["request"] is not None:
            self.request(b)
        else:
            self.need(self.session and b["session"] == self.session, "SESSION_MISMATCH")
            if phase == "LOAD_INTENT":
                self.authorized(b)
                self.binding(b)
                self.need(not self.ready and not self.loading and provider not in self.active, "LOAD_ORDER")
                self.loading = provider
            elif phase in {"ACTIVATE", "DEGRADE", "LOAD_FAIL"}:
                plugin = self.binding(b)
                self.need(self.loading == provider and provider is not None, "ACTIVATION_ORDER")
                if phase == "ACTIVATE":
                    self.need(set(plugin["requires"]) <= self.active, "UNRESOLVED_DEPENDENCY")
                    self.active.add(provider)
                else:
                    self.need((phase == "LOAD_FAIL") == plugin["required"], "FAILURE_POLICY")
                self.loading = None
            elif phase == "READY":
                self.authorized(b)
                self.need(not self.ready and not self.loading and all(not p["required"] or k in self.active
                          for k, p in self.providers.items()), "PARTIAL_REGISTRY")
                self.ready = True
            elif phase == "STOP":
                self.need(provider in self.active, "STOP_ORDER")
                self.active.remove(provider)
            elif phase == "CLOSE":
                self.need(not self.pending and not self.active and self.loading is None, "UNCLEAN_CLOSE")
                self.clear()
            elif phase == "SUBSCRIBE":
                self.authorized(b)
                self.need(self.ready and self.grant["subscribe"] and self.limits["notifications"],
                          "UNAUTHORIZED_SUBSCRIPTION", "authority")
                self.subscribed = True
            elif phase == "UNSUBSCRIBE":
                self.subscribed = False
            elif phase in {"DELIVER", "DUPLICATE"}:
                self.authorized(b)
                event = b["event"]
                self.need(self.subscribed and self.grant["subscribe"] and event in self.events
                          and (event["id"] in self.delivered) == (phase == "DUPLICATE"), "DELIVERY")
                self.delivered.add(event["id"])
            elif phase in {"BOOT_DENY", "ROLLBACK", "TRANSPORT", "SUBSCRIBE_DENY", "DELIVERY_DENY"}:
                self.need(b["status"] != "OK", "ERROR_STATUS")
            else:
                self.need(False, "UNKNOWN_PHASE")
        self.need(b["version"] == self.version and same(b["state"], self.state),
                  "STATE_PROJECTION", "state_version")

    def clear(self):
        self.session = self.loading = None
        self.active.clear()
        self.ready = self.subscribed = False

    def run(self, files, checkpoint):
        self.config(files)
        stream = files["chain.jsonl"]
        self.pos = 1
        self.need(stream, "EMPTY_CHAIN", "continuity")
        rows = stream.split(b"\n")
        for self.pos, raw in enumerate(rows[:-1], start=1):
            self.need(len(raw) <= 131072, "RECORD_LIMIT", "format")
            self.transition(self.structural(raw))
            self.report["records_checked"] = self.pos
        self.pos = len(rows)
        self.need(rows[-1] == b"", "INCOMPLETE_TAIL", "format")
        self.report["checks"].update({k: "pass" for k in CHECKS[:8]})
        tip = dict(project=self.project, segment=1, seq=len(self.hashes), hash=self.hashes[-1])
        if checkpoint is not None:
            self.pos = "checkpoint"
            anchor = json.loads(checkpoint.decode("utf8"), object_pairs_hook=pairs,
                                parse_int=integer, parse_float=invalid, parse_constant=invalid)
            self.need(set(anchor) == set(tip) and type(anchor["seq"]) is int and anchor["seq"] > 0,
                      "INVALID_CHECKPOINT", "checkpoint")
            n = anchor["seq"]
            self.pos = min(n, len(self.hashes) + 1)
            self.need(n <= len(self.hashes), "TRUNCATED", "checkpoint")
            self.need(same(anchor, {**tip, "seq": n, "hash": self.hashes[n - 1]}),
                      "CHECKPOINT_CONFLICT", "checkpoint")
            self.report["checks"]["checkpoint"] = "pass"
            self.report["checkpoint_coverage"] = [1, n]
            if n == len(self.hashes):
                self.report["tail_coverage"] = "matches_supplied_checkpoint"
        review = [self.review[k]["request"] for k in sorted(self.review)]
        state = dict(kind="snapshot", version=self.version, state=self.state, event_count=len(self.events),
                     delivered=len(self.delivered), pending=sorted(self.pending), review=review, tip=tip)
        self.report.update(unresolved=sorted(self.pending) + review, unclosed_session=self.session,
                           computed=state, redacted_records=self.redacted,
                           business_replay="committed_inputs_only" if self.redacted else "recomputed")
        for self.pos, expected, code in (("state.json", state, "STATE_EXPORT"),
                                         ("receipts.jsonl", self.receipts, "RECEIPT_EXPORT"),
                                         ("events.jsonl", self.events, "EVENT_EXPORT")):
            raw = files[self.pos]
            actual = records(raw) if self.pos.endswith("jsonl") else decode(raw)
            self.need(same(actual, expected), code, "exports")
        self.report["checks"]["exports"] = "pass"
        self.report["internal"] = "consistent"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--bundle", type=Path)
    mode.add_argument("--vector", type=Path)
    parser.add_argument("--checkpoint", type=Path)
    args = parser.parse_args()
    audit = Audit()
    report = audit.report
    paths, before = {}, {}
    exit_code = 0
    try:
        if args.vector:
            audit.need(not args.checkpoint, "UNEXPECTED_CHECKPOINT", "format")
            paths["vector"] = args.vector
        else:
            audit.need(args.bundle.is_dir() and not args.bundle.is_symlink(), "INVALID_BUNDLE", "format")
            paths = {name: args.bundle / name for name in FILES}
            if args.checkpoint:
                audit.need(not args.checkpoint.resolve().is_relative_to(args.bundle.resolve()),
                           "CHECKPOINT_INSIDE_BUNDLE", "checkpoint")
                paths["anchor"] = args.checkpoint
        missing = [k for k, path in paths.items() if not path.is_file()]
        report["missing_attachments"] = missing
        audit.need(not missing, "MISSING_ATTACHMENT", "exports")
        data = {}
        for name, path in paths.items():
            audit.pos = name
            data[name] = read(path)
            before[name] = sha(data[name])
        if args.vector:
            audit.verify_vector(data["vector"])
        else:
            audit.run(data, data.get("anchor"))
    except Problem as problem:
        report["first_error"] = problem.info
        report["checks"][problem.info["check"]] = "fail"
        exit_code = 2 if problem.info["code"] == "MISSING_ATTACHMENT" else 1
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError, OverflowError, OSError):
        report["first_error"] = dict(position=audit.pos, code="MALFORMED_OR_UNREADABLE", check="format")
        report["checks"]["format"] = "fail"
        exit_code = 1
    if before:
        try:
            unchanged = all(sha(read(paths[k])) == value for k, value in before.items())
        except (ValueError, OSError):
            unchanged = False
        report["input_files_unchanged"] = unchanged
        report["checks"]["unchanged"] = "pass" if unchanged else "fail"
        if not unchanged:
            report["first_error"] = report["first_error"] or dict(position="bundle", code="INPUT_CHANGED",
                                                                  check="unchanged")
            exit_code = 1
    if exit_code == 1:
        report["internal"] = "failed"
    print(json.dumps(report, ensure_ascii=True, sort_keys=True, allow_nan=False))
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
