//! K10. Diagnose the resolved graph, never the failure of cargo itself.
use serde_json::{Value, json};
use std::{
    collections::{BTreeMap, BTreeSet, VecDeque},
    env, fs,
    path::{Path, PathBuf},
    process::Command,
};
use syn::{Item, UseTree, visit::Visit};

fn root() -> PathBuf {
    Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../..")
        .canonicalize()
        .unwrap()
}

fn evidence(name: &str, value: Value) {
    if let Some(path) = env::var_os("BE_ARCH_DIR") {
        let dir = PathBuf::from(path);
        fs::create_dir_all(&dir).unwrap();
        fs::write(
            dir.join(format!("{name}.json")),
            serde_json::to_vec_pretty(&value).unwrap(),
        )
        .unwrap();
    }
}

fn metadata(root: &Path, locked: bool) -> Value {
    let mut cargo = Command::new(env!("CARGO"));
    cargo.current_dir(root).args([
        "metadata",
        "--format-version",
        "1",
        "--all-features",
        "--offline",
    ]);
    if locked {
        cargo.arg("--locked");
    }
    let out = cargo.output().unwrap();
    assert!(
        out.status.success(),
        "metadata failed: {}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}

fn check_graph(root: &Path, meta: &Value) -> Result<Vec<String>, String> {
    let packages: BTreeMap<_, _> = meta["packages"]
        .as_array()
        .unwrap()
        .iter()
        .map(|p| (p["id"].as_str().unwrap(), p))
        .collect();
    let graph: BTreeMap<_, _> = meta["resolve"]["nodes"]
        .as_array()
        .unwrap()
        .iter()
        .map(|n| (n["id"].as_str().unwrap(), n))
        .collect();
    let locate = |rel: &str, name: &str| {
        let expected = root.join(rel).canonicalize().unwrap();
        let matches: Vec<_> = packages
            .iter()
            .filter(|(_, p)| {
                p["name"] == name
                    && p["source"].is_null()
                    && Path::new(p["manifest_path"].as_str().unwrap())
                        .canonicalize()
                        .unwrap()
                        == expected
            })
            .collect();
        assert_eq!(matches.len(), 1, "missing or ambiguous {name}");
        *matches[0].0
    };
    let core = locate("crates/core/Cargo.toml", "breakengine-core");
    let api = locate("crates/host-api/Cargo.toml", "host-api");
    let mut todo = VecDeque::from([(core, "breakengine-core".to_owned())]);
    let mut seen = BTreeSet::new();
    let mut allowed = vec![];
    while let Some((id, path)) = todo.pop_front() {
        if !seen.insert(id) {
            continue;
        }
        let p = packages[id];
        let directory = Path::new(p["manifest_path"].as_str().unwrap())
            .canonicalize()
            .unwrap()
            .parent()
            .unwrap()
            .to_path_buf();
        if !directory.starts_with(root.canonicalize().unwrap())
            || p["targets"].as_array().unwrap().iter().any(|target| {
                let source = Path::new(target["src_path"].as_str().unwrap());
                source
                    .canonicalize()
                    .map_or(true, |s| !s.starts_with(&directory))
            })
        {
            return Err(format!("K10 external source: {path}"));
        }
        if p["targets"].as_array().unwrap().iter().any(|t| {
            t["kind"]
                .as_array()
                .unwrap()
                .iter()
                .any(|k| k == "custom-build" || k == "proc-macro")
        }) {
            return Err(format!("K10 build script or proc macro: {path}"));
        }
        allowed.push(path.clone());
        let node = graph[id];
        let resolved: BTreeSet<_> = node["dependencies"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap())
            .collect();
        let edges: BTreeSet<_> = node["deps"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v["pkg"].as_str().unwrap())
            .collect();
        if edges != resolved {
            return Err(format!("K10 incomplete edge set: {path}"));
        }
        for dep in resolved {
            let trail = format!("{path} -> {}", packages[dep]["name"].as_str().unwrap());
            if dep != api && packages[dep]["name"] == "host-api" {
                return Err(format!("K10 different package ID: {trail}"));
            }
            if id != core || dep != api {
                return Err(format!("K10 forbidden: {trail}"));
            }
            todo.push_back((dep, trail));
        }
        // Dev edges of a non-root dependency can be elided by Cargo. Treat
        // unresolved declarations (including optional/target entries) as closed.
        for d in p["dependencies"].as_array().unwrap() {
            let valid = id == core
                && d["name"] == "host-api"
                && d["source"].is_null()
                && d["path"]
                    .as_str()
                    .and_then(|s| Path::new(s).canonicalize().ok())
                    == root.join("crates/host-api").canonicalize().ok()
                && edges.contains(api);
            if !valid {
                return Err(format!("K10 declaration: {path} -> {}", d["name"]));
            }
        }
    }
    if !seen.contains(api) {
        return Err("K10 host-api missing".into());
    }
    Ok(allowed)
}

#[test]
fn actual_ids_and_paths() {
    let workspace = root();
    let allowed = check_graph(&workspace, &metadata(&workspace, true)).unwrap();
    assert_eq!(allowed.len(), 2);
    evidence(
        "resolved",
        json!({"metadata_exit":0,"paths":allowed,"external_allowlist":[]}),
    );
}

struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        if self.0.starts_with(env::temp_dir())
            && self
                .0
                .file_name()
                .unwrap()
                .to_string_lossy()
                .starts_with("be-k10-")
        {
            fs::remove_dir_all(&self.0).unwrap();
        }
    }
}

fn clone_sources(src: &Path, dst: &Path) {
    fs::create_dir_all(dst).unwrap();
    for entry in fs::read_dir(src).unwrap() {
        let entry = entry.unwrap();
        let target = dst.join(entry.file_name());
        assert!(!entry.file_type().unwrap().is_symlink());
        if entry.path().is_dir() {
            clone_sources(&entry.path(), &target);
        } else {
            fs::copy(entry.path(), target).unwrap();
        }
    }
}

fn negative(label: &str, middle: bool, declaration: &str, expected: &str) {
    let dir = env::temp_dir().join(format!("be-k10-{}-{label}", std::process::id()));
    fs::create_dir(&dir).unwrap();
    let _cleanup = Scratch(dir.clone());
    let src = root();
    clone_sources(&src.join("crates"), &dir.join("crates"));
    let manifest = fs::read_to_string(src.join("Cargo.toml")).unwrap();
    let ws = manifest
        .lines()
        .map(|l| {
            if l.starts_with("members = ") {
                r#"members = ["crates/host-api", "crates/core", "forbidden"]"#
            } else {
                l
            }
        })
        .collect::<Vec<_>>()
        .join("\n");
    fs::write(
        dir.join("Cargo.toml"),
        ws.replace("[workspace]", "[workspace]\nexclude = [\"impostor\"]"),
    )
    .unwrap();
    if label == "impostor" {
        fs::create_dir_all(dir.join("impostor/src")).unwrap();
        fs::write(
            dir.join("impostor/Cargo.toml"),
            "[package]\nname='host-api'\nversion='9.0.0'\nedition='2024'\n",
        )
        .unwrap();
        fs::write(
            dir.join("impostor/src/lib.rs"),
            "pub fn direct_time()->std::time::Instant{std::time::Instant::now()}",
        )
        .unwrap();
    }
    if label == "custom-build" {
        fs::write(
            dir.join("crates/host-api/build.rs"),
            r#"fn main(){println!("cargo::warning=unexpected");}"#,
        )
        .unwrap();
    }
    fs::create_dir_all(dir.join("forbidden/src")).unwrap();
    fs::write(
        dir.join("forbidden/Cargo.toml"),
        "[package]\nname='forbidden'\nversion='0.1.0'\nedition='2024'\n",
    )
    .unwrap();
    fs::write(
        dir.join("forbidden/src/lib.rs"),
        "pub fn platform_pid()->u32{std::process::id()}",
    )
    .unwrap();
    let who = if middle { "host-api" } else { "core" };
    let dest = dir.join(format!("crates/{who}/Cargo.toml"));
    let original = fs::read_to_string(&dest).unwrap();
    fs::write(&dest, format!("{original}\n{declaration}\n")).unwrap();
    let _ = metadata(&dir, false);
    let meta = metadata(&dir, true);
    let err = check_graph(&dir, &meta).unwrap_err();
    assert_eq!(err, expected);
    evidence(
        label,
        json!({"metadata_exit":0,"diagnostic":err,"injected":declaration}),
    );
    assert!(check_graph(&src, &metadata(&src, true)).is_ok());
}

#[test]
fn disguised_identity_and_custom_build_are_rejected() {
    negative(
        "impostor",
        false,
        "unreviewed={package='host-api',path='../../impostor'}",
        "K10 different package ID: breakengine-core -> host-api",
    );
    negative(
        "custom-build",
        true,
        "# implicit build.rs",
        "K10 build script or proc macro: breakengine-core -> host-api",
    );
}

#[test]
fn rejects_direct_resolved_path() {
    negative(
        "direct",
        false,
        "forbidden = {path='../../forbidden'}",
        "K10 forbidden: breakengine-core -> forbidden",
    );
}

#[test]
fn rejects_indirect_resolved_path() {
    negative(
        "indirect",
        true,
        "[dependencies]\nforbidden = {path='../../forbidden'}",
        "K10 forbidden: breakengine-core -> host-api -> forbidden",
    );
}

#[test]
fn build_dev_optional_and_target_edges() {
    for (name, header, suffix) in [
        ("build", "[build-dependencies]", ""),
        ("dev", "[dev-dependencies]", ""),
        ("optional", "", ", optional=true"),
        (
            "target",
            "[target.'cfg(target_os=\"freebsd\")'.dependencies]",
            "",
        ),
    ] {
        negative(
            name,
            false,
            &format!("{header}\nrenamed = {{package='forbidden',path='../../forbidden'{suffix}}}"),
            "K10 forbidden: breakengine-core -> forbidden",
        );
    }
}

#[derive(Default)]
struct Bypass(Vec<String>);
impl Bypass {
    fn inspect(&mut self, name: &str) {
        if matches!(
            name,
            "fs" | "process"
                | "net"
                | "os"
                | "env"
                | "ffi"
                | "SystemTime"
                | "Instant"
                | "thread"
                | "Command"
                | "File"
                | "OpenOptions"
                | "TcpStream"
                | "UdpSocket"
                | "include"
                | "include_bytes"
                | "include_str"
                | "asm"
                | "global_asm"
                | "option_env"
                | "stdout"
                | "stderr"
                | "stdin"
                | "println"
                | "eprintln"
                | "dbg"
        ) {
            self.0.push(name.to_owned());
        }
    }
    fn imports(&mut self, tree: &UseTree) {
        match tree {
            UseTree::Path(t) => {
                self.inspect(&t.ident.to_string());
                self.imports(&t.tree);
            }
            UseTree::Name(t) => self.inspect(&t.ident.to_string()),
            UseTree::Rename(t) => self.inspect(&t.ident.to_string()),
            UseTree::Glob(_) => self.0.push("glob".into()),
            UseTree::Group(t) => {
                for item in &t.items {
                    self.imports(item);
                }
            }
        }
    }
    fn tokens(&mut self, tokens: String) {
        for token in tokens.split(|c: char| !(c.is_alphanumeric() || c == '_')) {
            self.inspect(token);
        }
    }
}
impl<'ast> Visit<'ast> for Bypass {
    fn visit_item(&mut self, i: &'ast Item) {
        match i {
            Item::ForeignMod(_) | Item::ExternCrate(_) => self.0.push("extern".into()),
            Item::Use(u) => self.imports(&u.tree),
            _ => (),
        }
        syn::visit::visit_item(self, i);
    }
    fn visit_path(&mut self, path: &'ast syn::Path) {
        for segment in &path.segments {
            self.inspect(&segment.ident.to_string());
        }
        syn::visit::visit_path(self, path);
    }
    fn visit_macro(&mut self, m: &'ast syn::Macro) {
        self.tokens(m.tokens.to_string());
        syn::visit::visit_macro(self, m);
    }
    fn visit_attribute(&mut self, a: &'ast syn::Attribute) {
        if a.path().is_ident("path") || a.path().is_ident("link") {
            self.0.push("attribute".into());
        }
        syn::visit::visit_attribute(self, a);
    }
    fn visit_expr_unsafe(&mut self, _: &'ast syn::ExprUnsafe) {
        self.0.push("unsafe".into());
    }
}

fn scan(path: &Path) {
    for entry in fs::read_dir(path).unwrap() {
        let entry = entry.unwrap();
        assert!(!entry.file_type().unwrap().is_symlink());
        let file = entry.path();
        if file.is_dir() {
            scan(&file);
        } else if file.extension().is_some_and(|e| e == "rs") {
            let source = fs::read_to_string(&file).unwrap();
            let mut visitor = Bypass::default();
            visitor.visit_file(&syn::parse_file(&source).unwrap());
            assert!(visitor.0.is_empty(), "K10 {:?} in {file:?}", visitor.0);
        }
    }
}

#[test]
fn platform_bypasses_are_separate_from_graph() {
    for bad in [
        "use std::{fs as files, io};",
        "use std::net::TcpListener;",
        "fn f(){ std :: process :: exit(1) }",
        "fn f(){let _=std::time::Instant::now();}",
        "unsafe extern \"C\" {fn platform();}",
        "fn f(){ println!(\"x\"); }",
        "fn f(){ let _=include_str!(\"secret\"); }",
    ] {
        let mut visitor = Bypass::default();
        visitor.visit_file(&syn::parse_file(bad).unwrap());
        assert!(!visitor.0.is_empty(), "missed {bad}");
    }
    for dir in ["crates/core", "crates/host-api"] {
        scan(&root().join(dir));
    }
}
