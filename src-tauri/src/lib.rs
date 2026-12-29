use serde::Serialize;
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant, UNIX_EPOCH};
#[cfg(target_os = "macos")]
use tauri::menu::{MenuBuilder, PredefinedMenuItem, SubmenuBuilder};
use tauri::{AppHandle, Manager, RunEvent, Runtime};

#[cfg(unix)]
use std::os::unix::fs::PermissionsExt;
#[cfg(unix)]
use std::os::unix::process::CommandExt;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x08000000;

#[derive(Debug, Clone, Serialize)]
pub struct BackendInfoPayload {
    pub base_url: String,
    pub ready: bool,
    pub mode: String,
    pub data_dir: String,
    pub status_message: Option<String>,
    pub error: Option<String>,
}

struct BackendStateInner {
    info: BackendInfoPayload,
    child: Option<Child>,
}

#[derive(Clone)]
struct SharedBackendState {
    inner: Arc<Mutex<BackendStateInner>>,
}

impl SharedBackendState {
    fn new(info: BackendInfoPayload, child: Option<Child>) -> Self {
        Self {
            inner: Arc::new(Mutex::new(BackendStateInner { info, child })),
        }
    }

    fn snapshot(&self) -> BackendInfoPayload {
        match self.inner.lock() {
            Ok(guard) => guard.info.clone(),
            Err(poisoned) => poisoned.into_inner().info.clone(),
        }
    }

    fn set_status(&self, msg: &str) {
        if let Ok(mut guard) = self.inner.lock() {
            guard.info.status_message = Some(msg.to_string());
        }
    }

    fn set_child_and_mode(&self, child: Child, mode: String) {
        if let Ok(mut guard) = self.inner.lock() {
            guard.child = Some(child);
            guard.info.mode = mode;
        }
    }

    fn set_ready(&self) {
        if let Ok(mut guard) = self.inner.lock() {
            guard.info.ready = true;
            guard.info.error = None;
            guard.info.status_message = None;
        }
    }

    fn set_error(&self, msg: String) {
        if let Ok(mut guard) = self.inner.lock() {
            guard.info.ready = false;
            guard.info.mode = "error".to_string();
            guard.info.error = Some(msg);
        }
    }

    fn check_child_exited(&self) -> Option<String> {
        let mut guard = self.inner.lock().ok()?;
        let child = guard.child.as_mut()?;
        match child.try_wait() {
            Ok(Some(status)) => {
                guard.child = None;
                Some(format!("后端 Sidecar 进程提前退出（{status}）"))
            }
            Ok(None) => None,
            Err(err) => Some(format!("无法查询后端进程状态：{err}")),
        }
    }

    fn stop_sidecar(&self) {
        let mut child_opt = match self.inner.lock() {
            Ok(mut guard) => guard.child.take(),
            Err(poisoned) => poisoned.into_inner().child.take(),
        };

        if let Some(ref mut child) = child_opt {
            terminate_child_gracefully(child);
        }
    }
}

struct SidecarGuard {
    state: SharedBackendState,
}

impl Drop for SidecarGuard {
    fn drop(&mut self) {
        self.state.stop_sidecar();
    }
}

fn terminate_child_gracefully(child: &mut Child) {
    let pid = child.id();

    #[cfg(unix)]
    {
        unsafe {
            libc::kill(-(pid as i32), libc::SIGTERM);
            libc::kill(pid as i32, libc::SIGTERM);
        }
    }

    #[cfg(windows)]
    {
        let _ = Command::new("taskkill")
            .args(["/F", "/T", "/PID", &pid.to_string()])
            .creation_flags(CREATE_NO_WINDOW)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status();
        let _ = child.kill();
    }

    #[cfg(all(not(unix), not(windows)))]
    {
        let _ = child.kill();
    }

    let deadline = Instant::now() + Duration::from_millis(2500);
    while Instant::now() < deadline {
        match child.try_wait() {
            Ok(Some(_)) => return,
            Ok(None) => std::thread::sleep(Duration::from_millis(60)),
            Err(_) => break,
        }
    }

    #[cfg(unix)]
    unsafe {
        libc::kill(-(pid as i32), libc::SIGKILL);
        libc::kill(pid as i32, libc::SIGKILL);
    }

    let _ = child.kill();
    let _ = child.wait();
}

fn allocate_ephemeral_port() -> Result<u16, String> {
    let listener = TcpListener::bind("127.0.0.1:0")
        .map_err(|e| format!("无法分配空闲本地端口：{e}"))?;
    let port = listener
        .local_addr()
        .map_err(|e| format!("无法读取已分配端口：{e}"))?
        .port();
    Ok(port)
}

fn resolve_data_dir<R: Runtime>(app: &AppHandle<R>) -> Result<PathBuf, String> {
    if let Ok(override_dir) = std::env::var("CRITIREAD_DESKTOP_DATA_DIR") {
        let trimmed = override_dir.trim();
        if !trimmed.is_empty() {
            let p = PathBuf::from(trimmed);
            std::fs::create_dir_all(&p)
                .map_err(|e| format!("无法创建自定义数据目录 {}: {e}", p.display()))?;
            return Ok(p);
        }
    }

    if cfg!(debug_assertions) {
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let workspace_data = manifest_dir
            .parent()
            .unwrap_or(&manifest_dir)
            .join("backend")
            .join("data");
        std::fs::create_dir_all(&workspace_data)
            .map_err(|e| format!("无法创建开发态数据目录 {}: {e}", workspace_data.display()))?;
        return Ok(workspace_data);
    }

    let app_data = app
        .path()
        .app_data_dir()
        .map_err(|e| format!("无法获取系统应用数据目录：{e}"))?
        .join("data");
    std::fs::create_dir_all(&app_data)
        .map_err(|e| format!("无法创建应用数据目录 {}: {e}", app_data.display()))?;
    Ok(app_data)
}

fn sidecar_exe_filename() -> &'static str {
    #[cfg(windows)]
    {
        "critiread-backend.exe"
    }
    #[cfg(not(windows))]
    {
        "critiread-backend"
    }
}

fn locate_sidecar_tar(resource_dir: Option<PathBuf>) -> Option<PathBuf> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Some(res_dir) = resource_dir {
        candidates.push(res_dir.join("sidecar-runtime.tar"));
        candidates.push(res_dir.join("resources").join("sidecar-runtime.tar"));
    }
    if let Ok(exe_path) = std::env::current_exe() {
        if let Some(exe_dir) = exe_path.parent() {
            candidates.push(exe_dir.join("sidecar-runtime.tar"));
            if let Some(contents_dir) = exe_dir.parent() {
                candidates.push(contents_dir.join("Resources").join("sidecar-runtime.tar"));
            }
        }
    }
    candidates.push(
        PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("resources")
            .join("sidecar-runtime.tar"),
    );

    candidates.into_iter().find(|p| {
        p.is_file() && p.metadata().map(|m| m.len() > 2048).unwrap_or(false)
    })
}

fn unpack_tar_archive(tar_path: &Path, dest_dir: &Path) -> Result<(), String> {
    #[cfg(windows)]
    let mut cmd = {
        let system_root = std::env::var_os("SystemRoot")
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(r"C:\Windows"));
        let sys_tar = system_root.join("System32").join("tar.exe");
        let program = if sys_tar.is_file() {
            sys_tar
        } else {
            PathBuf::from("tar")
        };
        let mut c = Command::new(program);
        c.arg("-xf")
            .arg(tar_path)
            .arg("-C")
            .arg(dest_dir)
            .creation_flags(CREATE_NO_WINDOW);
        c
    };

    #[cfg(not(windows))]
    let mut cmd = {
        let os_tar = Path::new("/usr/bin/tar");
        let program = if os_tar.is_file() {
            os_tar
        } else {
            Path::new("tar")
        };
        let mut c = Command::new(program);
        c.arg("-xpf").arg(tar_path).arg("-C").arg(dest_dir);
        c
    };

    let output = cmd
        .stdin(Stdio::null())
        .output()
        .map_err(|e| format!("无法调用系统 tar 解压引擎归档：{e}"))?;

    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        return Err(format!(
            "系统 tar 解压失败 ({}): {}",
            output.status,
            stderr.trim()
        ));
    }
    Ok(())
}

fn ensure_extracted_onedir_sidecar(
    tar_path: &Path,
    data_dir: &Path,
    state: &SharedBackendState,
) -> Result<PathBuf, String> {
    let meta = std::fs::metadata(tar_path)
        .map_err(|e| format!("无法读取内置引擎归档 {}: {e}", tar_path.display()))?;
    let mtime_secs = meta
        .modified()
        .ok()
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let version = env!("CARGO_PKG_VERSION");
    let fingerprint = format!("{version}-{}-{mtime_secs}", meta.len());

    let runtime_root = data_dir
        .parent()
        .unwrap_or(data_dir)
        .join("sidecar-runtime");
    let version_dir = runtime_root.join(format!("v{version}"));
    let ready_marker = version_dir.join(".ready");
    let exe_path = version_dir.join(sidecar_exe_filename());

    // Fast path: already extracted for this exact version & build (0ms overhead!)
    if exe_path.is_file() {
        if let Ok(saved) = std::fs::read_to_string(&ready_marker) {
            if saved.trim() == fingerprint {
                return Ok(exe_path);
            }
        }
    }

    // First-ever launch for this version: extract once into persistent versioned dir
    state.set_status("首次启动正在准备本地运行环境（仅需一次）...");
    std::fs::create_dir_all(&runtime_root)
        .map_err(|e| format!("无法创建运行环境目录 {}: {e}", runtime_root.display()))?;

    // Remove stale previous versions / partial extractions to avoid disk bloat
    if let Ok(entries) = std::fs::read_dir(&runtime_root) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                let _ = std::fs::remove_dir_all(&p);
            } else {
                let _ = std::fs::remove_file(&p);
            }
        }
    }

    let staging_dir = runtime_root.join(format!(".extracting-{}", std::process::id()));
    std::fs::create_dir_all(&staging_dir)
        .map_err(|e| format!("无法创建解压临时目录 {}: {e}", staging_dir.display()))?;

    if let Err(err) = unpack_tar_archive(tar_path, &staging_dir) {
        let _ = std::fs::remove_dir_all(&staging_dir);
        return Err(format!("解压本地引擎运行环境失败：{err}"));
    }

    let mut rename_err: Option<std::io::Error> = None;
    for attempt in 0..5 {
        match std::fs::rename(&staging_dir, &version_dir) {
            Ok(()) => {
                rename_err = None;
                break;
            }
            Err(err) => {
                rename_err = Some(err);
                if attempt < 4 {
                    std::thread::sleep(Duration::from_millis(100));
                }
            }
        }
    }
    if let Some(err) = rename_err {
        let _ = std::fs::remove_dir_all(&staging_dir);
        return Err(format!("切换本地引擎目录失败：{err}"));
    }

    if !exe_path.is_file() {
        return Err(format!(
            "解压完成但未找到内置引擎可执行文件：{}",
            exe_path.display()
        ));
    }

    #[cfg(unix)]
    {
        if let Ok(m) = std::fs::metadata(&exe_path) {
            let mut perms = m.permissions();
            perms.set_mode(0o755);
            let _ = std::fs::set_permissions(&exe_path, perms);
        }
    }

    std::fs::write(&ready_marker, &fingerprint)
        .map_err(|e| format!("写入运行环境就绪标记失败：{e}"))?;

    Ok(exe_path)
}

fn spawn_backend_sidecar(
    port: u16,
    data_dir: &Path,
    resource_dir: Option<PathBuf>,
    state: &SharedBackendState,
) -> Result<(Child, String), String> {
    let port_str = port.to_string();
    let data_dir_str = data_dir.to_string_lossy().to_string();

    // In debug mode, prefer launching workspace venv Python directly so Python edits need no rebuild
    if cfg!(debug_assertions) {
        let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
        let backend_dir = manifest_dir
            .parent()
            .unwrap_or(&manifest_dir)
            .join("backend");
        #[cfg(windows)]
        let venv_python = backend_dir.join(".venv").join("Scripts").join("python.exe");
        #[cfg(not(windows))]
        let venv_python = backend_dir.join(".venv").join("bin").join("python");

        let entry_script = backend_dir.join("sidecar_entry.py");

        if venv_python.is_file() && entry_script.is_file() {
            state.set_status("正在启动开发态本地后端...");
            let mut cmd = Command::new(&venv_python);
            cmd.current_dir(&backend_dir)
                .arg(&entry_script)
                .arg("--host")
                .arg("127.0.0.1")
                .arg("--port")
                .arg(&port_str)
                .arg("--data-dir")
                .arg(&data_dir_str)
                .arg("--log-level")
                .arg("info")
                .env("CRITIREAD_DATA_DIR", &data_dir_str)
                .stdin(Stdio::null())
                .stdout(Stdio::inherit())
                .stderr(Stdio::inherit());

            #[cfg(unix)]
            cmd.process_group(0);

            #[cfg(windows)]
            cmd.creation_flags(CREATE_NO_WINDOW);

            let child = cmd
                .spawn()
                .map_err(|e| format!("启动开发态 Python 后端失败：{e}"))?;
            return Ok((child, "dev_python".to_string()));
        }
    }

    let tar_path = locate_sidecar_tar(resource_dir).ok_or_else(|| {
        "未找到内置 sidecar-runtime.tar 引擎归档，请先执行 python3 scripts/build_sidecar.py"
            .to_string()
    })?;

    let sidecar_bin = ensure_extracted_onedir_sidecar(&tar_path, data_dir, state)?;
    state.set_status("正在连接本地文献解析引擎...");

    let mut cmd = Command::new(&sidecar_bin);
    cmd.arg("--host")
        .arg("127.0.0.1")
        .arg("--port")
        .arg(&port_str)
        .arg("--data-dir")
        .arg(&data_dir_str)
        .arg("--log-level")
        .arg("warning")
        .env("CRITIREAD_DATA_DIR", &data_dir_str)
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::inherit());

    #[cfg(unix)]
    cmd.process_group(0);

    #[cfg(windows)]
    cmd.creation_flags(CREATE_NO_WINDOW);

    let child = cmd
        .spawn()
        .map_err(|e| format!("启动内置 Sidecar ({}) 失败：{e}", sidecar_bin.display()))?;
    Ok((child, "bundled_onedir".to_string()))
}

fn probe_health_once(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(250)) else {
        return false;
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(400)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(400)));
    let req = format!(
        "GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n"
    );
    if stream.write_all(req.as_bytes()).is_err() {
        return false;
    }
    let mut buf = Vec::with_capacity(512);
    let _ = stream.read_to_end(&mut buf);
    let resp = String::from_utf8_lossy(&buf);
    resp.contains("200 OK") && resp.contains("critiread-backend")
}

fn spawn_bootstrap_and_poller(
    port: u16,
    data_dir: PathBuf,
    resource_dir: Option<PathBuf>,
    state: SharedBackendState,
) {
    std::thread::spawn(move || {
        match spawn_backend_sidecar(port, &data_dir, resource_dir, &state) {
            Ok((child, mode)) => {
                state.set_child_and_mode(child, mode);
            }
            Err(err_msg) => {
                state.set_error(err_msg);
                return;
            }
        }

        let deadline = Instant::now() + Duration::from_secs(45);
        while Instant::now() < deadline {
            if let Some(exit_err) = state.check_child_exited() {
                state.set_error(exit_err);
                return;
            }
            if probe_health_once(port) {
                state.set_ready();
                return;
            }
            std::thread::sleep(Duration::from_millis(75));
        }
        if !state.snapshot().ready {
            state.set_error("本地精读引擎启动超时（45s），请检查终端日志".to_string());
        }
    });
}

#[cfg(target_os = "macos")]
fn build_native_menu<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<tauri::menu::Menu<R>> {
    let app_submenu = SubmenuBuilder::new(app, "CritiRead")
        .item(&PredefinedMenuItem::about(app, None, None)?)
        .separator()
        .item(&PredefinedMenuItem::services(app, None)?)
        .separator()
        .item(&PredefinedMenuItem::hide(app, None)?)
        .item(&PredefinedMenuItem::hide_others(app, None)?)
        .item(&PredefinedMenuItem::show_all(app, None)?)
        .separator()
        .item(&PredefinedMenuItem::quit(app, None)?)
        .build()?;

    let edit_submenu = SubmenuBuilder::new(app, "Edit")
        .item(&PredefinedMenuItem::undo(app, None)?)
        .item(&PredefinedMenuItem::redo(app, None)?)
        .separator()
        .item(&PredefinedMenuItem::cut(app, None)?)
        .item(&PredefinedMenuItem::copy(app, None)?)
        .item(&PredefinedMenuItem::paste(app, None)?)
        .item(&PredefinedMenuItem::select_all(app, None)?)
        .build()?;

    let window_submenu = SubmenuBuilder::new(app, "Window")
        .item(&PredefinedMenuItem::minimize(app, None)?)
        .item(&PredefinedMenuItem::maximize(app, None)?)
        .separator()
        .item(&PredefinedMenuItem::close_window(app, None)?)
        .build()?;

    MenuBuilder::new(app)
        .item(&app_submenu)
        .item(&edit_submenu)
        .item(&window_submenu)
        .build()
}

#[tauri::command]
fn get_backend_info(state: tauri::State<'_, SharedBackendState>) -> BackendInfoPayload {
    state.snapshot()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let builder = tauri::Builder::default();

    #[cfg(target_os = "macos")]
    let builder = builder.menu(|app| build_native_menu(app));

    let app = builder
        .setup(|app| {
            let handle = app.handle();
            let port = allocate_ephemeral_port().unwrap_or(18000);
            let base_url = format!("http://127.0.0.1:{port}");
            let resource_dir = handle.path().resource_dir().ok();

            let shared = match resolve_data_dir(handle) {
                Ok(dir) => {
                    let info = BackendInfoPayload {
                        base_url,
                        ready: false,
                        mode: "starting".to_string(),
                        data_dir: dir.to_string_lossy().to_string(),
                        status_message: Some("正在启动本地文献解析引擎...".to_string()),
                        error: None,
                    };
                    let st = SharedBackendState::new(info, None);
                    spawn_bootstrap_and_poller(port, dir, resource_dir, st.clone());
                    st
                }
                Err(err_msg) => {
                    let info = BackendInfoPayload {
                        base_url,
                        ready: false,
                        mode: "error".to_string(),
                        data_dir: String::new(),
                        status_message: None,
                        error: Some(err_msg),
                    };
                    SharedBackendState::new(info, None)
                }
            };

            app.manage(shared.clone());
            app.manage(SidecarGuard { state: shared });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![get_backend_info])
        .build(tauri::generate_context!())
        .expect("error while building CritiRead Tauri application");

    app.run(|app_handle, event| match event {
        RunEvent::ExitRequested { .. } | RunEvent::Exit => {
            if let Some(state) = app_handle.try_state::<SharedBackendState>() {
                state.stop_sidecar();
            }
        }
        _ => {}
    });
}
