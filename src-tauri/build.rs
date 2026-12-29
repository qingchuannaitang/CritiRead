use std::fs;
use std::path::Path;

fn main() {
    // Ensure placeholder sidecar-runtime.tar exists so fresh `cargo check` succeeds
    // even before `python scripts/build_sidecar.py` has been run.
    let res_dir = Path::new("resources");
    let tar_path = res_dir.join("sidecar-runtime.tar");
    if !tar_path.exists() {
        let _ = fs::create_dir_all(res_dir);
        let _ = fs::write(&tar_path, [0u8; 1024]);
    }
    tauri_build::build()
}
