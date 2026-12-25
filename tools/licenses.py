"""Fail closed on drift in the candidate dependency inventory and cached archives."""
from pathlib import Path
import re
import tomllib
from harness import ROOT, checksum, fingerprint, load, need

REGISTRY = "registry+https://github.com/rust-lang/crates.io-index"
APPROVED_SOURCE = "Cargo.lock / ADR 0002 experiment, owner review pending"
USES = {
    "bitflags": "SQLite flag representation",
    "block-buffer": "SHA-256 block buffering",
    "cc": "Compile SQLite amalgamation",
    "cfg-if": "Conditional platform selection",
    "cpufeatures": "SHA-256 CPU feature selection",
    "crypto-common": "Digest traits",
    "digest": "Hash API",
    "fallible-iterator": "SQLite fallible iterators",
    "fallible-streaming-iterator": "SQLite streaming rows",
    "find-msvc-tools": "MSVC discovery during C build",
    "foldhash": "SQLite map hash function",
    "generic-array": "Statically sized digest buffers",
    "hashbrown": "SQLite map implementation",
    "hashlink": "SQLite statement cache",
    "itoa": "JSON integer rendering",
    "libc": "Conditional CPU feature platform bindings",
    "libsqlite3-sys": "Bundled SQLite and bindings",
    "memchr": "JSON byte search",
    "pkg-config": "Conditional SQLite discovery",
    "proc-macro2": "Syntax-tree tokens for architecture tests",
    "quote": "Rust syntax support",
    "rusqlite": "Transactional store",
    "ryu": "JSON codec dependency, floats rejected",
    "serde": "Strict wire decoding API",
    "serde_core": "Serialization traits",
    "serde_derive": "Conditional derive support in dependency graph",
    "serde_json": "JSON protocol and canonical serialization",
    "sha2": "SHA-256 via RustCrypto",
    "shlex": "C compiler argument parsing",
    "smallvec": "SQLite small collections",
    "syn": "K10 source AST tests",
    "typenum": "Digest buffer sizes",
    "unicode-ident": "Syntax-tree identifier properties",
    "vcpkg": "Conditional Windows SQLite discovery",
    "version_check": "Build-time compiler capabilities",
    "windows-link": "Windows linkage",
    "windows-sys": "AppContainer, Job Objects and pipe handles"
}


def collect(meta):
    locked = tomllib.loads((ROOT / "Cargo.lock").read_text("utf-8"))
    pkgs = {(p["name"], p["version"]): p for p in locked["package"] if "source" in p}
    inventory = []
    supplemental = {}
    for pkg in sorted(meta["packages"], key=lambda x: x["name"]):
        name, version = pkg["name"], pkg["version"]
        folder = Path(pkg["manifest_path"]).parent
        if pkg["source"] is None:
            need(pkg["license"] == "Apache-2.0" and folder.resolve().is_relative_to(ROOT)
                 and pkg["publish"] == [], "local license, path or publish policy")
            continue
        lock = pkgs.pop((name, version))
        need(pkg["source"] == lock["source"] == REGISTRY, "unreviewed source for " + name)
        archive = folder.parents[2] / "cache" / folder.parent.name / (name + "-" + version + ".crate")
        need(archive.is_file() and fingerprint(archive) == lock["checksum"], "archive checksum " + name)
        scripts = [fingerprint(Path(t["src_path"])) for t in pkg["targets"] if "custom-build" in t["kind"]]
        docs = sorted(p for p in folder.iterdir() if p.is_file() and
                      p.name.upper().startswith(("LICENSE", "NOTICE", "COPYING")))
        need(docs and pkg["license"], "license not identified for " + name)
        notices = [p.relative_to(folder).as_posix() for p in folder.rglob("*")
                   if p.is_file() and p.name.upper().startswith("NOTICE")]
        need(not notices, "additional NOTICE review needed for " + name)
        inventory.append(dict(name=name, version=version, source=REGISTRY, purpose=USES[name],
                              license=pkg["license"], checksum=lock["checksum"], build_scripts=scripts,
                              license_files={p.name: fingerprint(p) for p in docs}, notices=notices))
        if name == "libsqlite3-sys":
            source = folder / "sqlite3" / "sqlite3.c"
            match = re.search(rb'#define SQLITE_VERSION\s+"([^"]+)"', source.read_bytes())
            need(match, "SQLite amalgamation version")
            supplemental["sqlite"] = dict(version=match[1].decode(), sha256=fingerprint(source),
                                          upstream="https://www.sqlite.org/copyright.html")
    need(not pkgs and supplemental, "unresolved lock entries or missing SQLite")
    return dict(provenance=APPROVED_SOURCE, kernel_registry_allowlist=[], packages=inventory,
                supplemental=supplemental)


def audit(meta):
    actual = collect(meta)
    need(actual == load(ROOT / "docs" / "dependencies.json"), "dependency inventory drift")
    need(checksum((ROOT / "LICENSE").read_text("utf8").encode()) ==
         "c71d239df91726fc519c6eb72d318ec65820627232b2f796219e87dcf35d0ab4", "original Apache license changed")
    return actual
