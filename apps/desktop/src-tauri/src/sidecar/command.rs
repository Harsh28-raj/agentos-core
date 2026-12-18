//! Which backend executable to start and how (SPEC-P1.3 "Sidecar command resolution").

use std::path::{Path, PathBuf};

use crate::brand;

/// Resolution order: the `AGENTOS_SIDECAR` override, the bundled sidecar next to the shell (P1.4), then the
/// CLI on PATH (`pip install -e backend`). Debug builds fall back to the repo checkout instead (`dev_checkout`).
pub fn resolve_program(env_override: Option<PathBuf>, bundled: Option<PathBuf>) -> PathBuf {
    env_override
        .filter(|path| !path.as_os_str().is_empty())
        .or(bundled)
        .unwrap_or_else(|| PathBuf::from(brand::CLI_NAME))
}

/// The bundled sidecar if it exists: the PyInstaller one-dir build that `tauri.sidecar.conf.json` installs as the
/// resource folder `agentosd/` (SPEC-P1.4). Where the bundler puts resources depends on the installer format.
pub fn bundled_sidecar(exe: &Path) -> Option<PathBuf> {
    let name = format!("{}{}", brand::SIDECAR_NAME, std::env::consts::EXE_SUFFIX);
    resource_dirs(exe)
        .into_iter()
        .map(|dir| dir.join(brand::SIDECAR_NAME).join(&name))
        .find(|path| path.is_file())
}

/// Folders that may hold bundled resources, relative to the shell executable: next to it (Windows NSIS),
/// `Contents/Resources` (macOS `.app`), `/usr/lib/<product>` (Linux `.deb` and AppImage, the exe is in `usr/bin`).
fn resource_dirs(exe: &Path) -> Vec<PathBuf> {
    let Some(dir) = exe.parent() else { return Vec::new() };
    vec![
        dir.to_path_buf(),
        dir.join("..").join("Resources"),
        dir.join("..").join("lib").join(brand::DISPLAY_NAME),
    ]
}

/// What to run: a program plus arguments placed before the backend's own (`serve --port …`).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Launcher {
    pub program: PathBuf,
    pub prefix_args: Vec<String>,
    pub cwd: Option<PathBuf>,
}

impl Launcher {
    /// The backend this machine should run (override → bundled → dev checkout in debug builds → PATH).
    pub fn for_this_machine() -> Self {
        let env_override = std::env::var_os(brand::env_name("SIDECAR")).map(PathBuf::from);
        let bundled = std::env::current_exe().ok().and_then(|exe| bundled_sidecar(&exe));
        if env_override.is_none()
            && bundled.is_none()
            && cfg!(debug_assertions)
            && let Some(dev) = dev_checkout()
        {
            return dev;
        }
        Self { program: resolve_program(env_override, bundled), prefix_args: Vec::new(), cwd: None }
    }

    /// A tokio command with piped stdio, killed if dropped, and no console window on Windows.
    pub fn command(&self, port: u16) -> tokio::process::Command {
        let mut cmd = tokio::process::Command::new(&self.program);
        if let Some(cwd) = &self.cwd {
            cmd.current_dir(cwd);
        }
        cmd.args(&self.prefix_args)
            .args(args(port))
            .envs(envs())
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::piped())
            .kill_on_drop(true); // ported idea: OpenJarvis `spawn_owned_child`
        #[cfg(windows)]
        {
            const CREATE_NO_WINDOW: u32 = 0x0800_0000;
            cmd.creation_flags(CREATE_NO_WINDOW);
        }
        cmd
    }
}

/// `pnpm tauri dev` in this repo: run `python -m app.cli` from `backend/` (no install or PATH setup needed).
fn dev_checkout() -> Option<Launcher> {
    let backend = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../../backend");
    backend.join("app").join("cli.py").is_file().then(|| Launcher {
        program: PathBuf::from("python"),
        prefix_args: vec!["-m".into(), "app.cli".into()],
        cwd: Some(backend),
    })
}

pub fn args(port: u16) -> Vec<String> {
    ["serve", "--port", &port.to_string(), "--handshake", "--exit-with-parent"]
        .map(String::from)
        .to_vec()
}

pub fn envs() -> Vec<(String, String)> {
    vec![(brand::env_name("MODE"), "desktop".to_string()), ("PYTHONUNBUFFERED".to_string(), "1".to_string())]
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn override_wins_then_bundled_then_cli() {
        let over = PathBuf::from("/dev/backend");
        let bundled = PathBuf::from("/app/agentosd");
        assert_eq!(resolve_program(Some(over.clone()), Some(bundled.clone())), over);
        assert_eq!(resolve_program(Some(PathBuf::new()), Some(bundled.clone())), bundled);
        assert_eq!(resolve_program(None, Some(bundled.clone())), bundled);
        assert_eq!(resolve_program(None, None), PathBuf::from(brand::CLI_NAME));
    }

    #[test]
    fn bundled_sidecar_is_the_one_dir_build_next_to_the_shell() {
        let root = std::env::temp_dir().join(format!("agentos-bundled-{}", std::process::id()));
        let folder = root.join(brand::SIDECAR_NAME);
        std::fs::create_dir_all(&folder).expect("temp dir");
        let shell = root.join(format!("desktop{}", std::env::consts::EXE_SUFFIX));
        assert_eq!(bundled_sidecar(&shell), None);

        let sidecar = folder.join(format!("{}{}", brand::SIDECAR_NAME, std::env::consts::EXE_SUFFIX));
        std::fs::write(&sidecar, b"").expect("fake sidecar");
        assert_eq!(bundled_sidecar(&shell), Some(sidecar));
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn bundled_sidecar_is_found_in_mac_and_linux_resource_folders() {
        let name = format!("{}{}", brand::SIDECAR_NAME, std::env::consts::EXE_SUFFIX);
        for (case, resources) in [("mac", vec!["Resources"]), ("linux", vec!["lib", brand::DISPLAY_NAME])] {
            let root = std::env::temp_dir().join(format!("agentos-res-{case}-{}", std::process::id()));
            let folder = resources.iter().fold(root.clone(), |p, part| p.join(part)).join(brand::SIDECAR_NAME);
            std::fs::create_dir_all(&folder).expect("temp dir");
            std::fs::create_dir_all(root.join("bin")).expect("bin dir");
            std::fs::write(folder.join(&name), b"").expect("fake sidecar");
            let shell = root.join("bin").join("desktop");
            assert!(bundled_sidecar(&shell).is_some(), "{case}");
            let _ = std::fs::remove_dir_all(&root);
        }
    }

    #[test]
    fn args_ask_for_handshake_and_exit_with_parent() {
        assert_eq!(args(4321), ["serve", "--port", "4321", "--handshake", "--exit-with-parent"]);
        assert!(envs().contains(&("AGENTOS_MODE".to_string(), "desktop".to_string())));
    }
}
