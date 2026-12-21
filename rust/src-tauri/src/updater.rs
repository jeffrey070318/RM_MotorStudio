//! 可选本地安装（与便携版并存）及 GitHub Release 在线检查与一键下载自更新（支持 Windows / Linux）。

use serde::{Deserialize, Serialize};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};
use std::process::Command;

pub const APP_VERSION: &str = "0.6.3.1";
const GITHUB_LATEST_RELEASE_API: &str =
    "https://api.github.com/repos/jeffrey070318/RM_MotorStudio/releases/latest";

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct InstallStatus {
    pub version: String,
    pub platform: String,
    pub current_exe: String,
    pub install_path: String,
    pub is_installed_copy: bool,
    pub local_install_exists: bool,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct UpdateCheckResult {
    pub current_version: String,
    pub latest_version: String,
    pub has_update: bool,
    pub release_url: String,
    pub notes: String,
    pub asset_name: Option<String>,
    pub download_url: Option<String>,
}

#[derive(Debug, Deserialize)]
struct GhRelease {
    tag_name: String,
    html_url: String,
    body: Option<String>,
    assets: Vec<GhAsset>,
}

#[derive(Debug, Deserialize)]
struct GhAsset {
    name: String,
    browser_download_url: String,
}

/// 比较 3/4 段版本号（如 "0.6.3.1" vs "v0.6.3"），返回 latest > current。
pub fn is_newer_version(current: &str, latest: &str) -> bool {
    let parse = |s: &str| -> (u32, u32, u32, u32) {
        let clean = s.trim().trim_start_matches(['v', 'V']);
        let mut parts = clean.split('.').map(|p| {
            p.chars()
                .take_while(|c| c.is_ascii_digit())
                .collect::<String>()
                .parse::<u32>()
                .unwrap_or(0)
        });
        (
            parts.next().unwrap_or(0),
            parts.next().unwrap_or(0),
            parts.next().unwrap_or(0),
            parts.next().unwrap_or(0),
        )
    };
    parse(latest) > parse(current)
}

/// 获取当前平台的可选本地安装目标路径（不修改系统全局目录，免管理员权限）。
pub fn default_install_path() -> Result<PathBuf, String> {
    #[cfg(target_os = "windows")]
    {
        let base = std::env::var("LOCALAPPDATA")
            .map(PathBuf::from)
            .map_err(|_| "无法读取 LOCALAPPDATA 环境变量".to_string())?;
        Ok(base.join("RM_MotorStudio").join("RM_MotorStudio.exe"))
    }
    #[cfg(not(target_os = "windows"))]
    {
        let home = std::env::var("HOME")
            .map(PathBuf::from)
            .map_err(|_| "无法读取 HOME 环境变量".to_string())?;
        Ok(home.join(".local").join("bin").join("rm-motor-studio"))
    }
}

/// 启动时清理上次热更新遗留的 .old 备份文件。
pub fn cleanup_old_binary() {
    if let Ok(exe) = std::env::current_exe() {
        let old = exe.with_extension("old");
        if old.exists() {
            let _ = fs::remove_file(old);
        }
    }
}

pub fn get_install_status() -> Result<InstallStatus, String> {
    let current = std::env::current_exe().map_err(|e| format!("无法获取当前程序路径：{}", e))?;
    let install_path = default_install_path()?;
    let same = current
        .canonicalize()
        .ok()
        .zip(install_path.canonicalize().ok())
        .map_or(false, |(a, b)| a == b);
    Ok(InstallStatus {
        version: APP_VERSION.to_string(),
        platform: std::env::consts::OS.to_string(),
        current_exe: current.display().to_string(),
        install_path: install_path.display().to_string(),
        is_installed_copy: same,
        local_install_exists: install_path.exists(),
    })
}

/// 将当前程序安装到用户本地目录并创建桌面/应用菜单快捷方式（便携版原文件保留不动）。
pub fn install_locally(create_desktop_shortcut: bool) -> Result<String, String> {
    let current = std::env::current_exe().map_err(|e| format!("无法获取当前程序路径：{}", e))?;
    let target = default_install_path()?;
    if let Some(parent) = target.parent() {
        fs::create_dir_all(parent).map_err(|e| format!("创建安装目录失败：{}", e))?;
    }
    let same = current
        .canonicalize()
        .ok()
        .zip(target.canonicalize().ok())
        .map_or(false, |(a, b)| a == b);
    if !same {
        fs::copy(&current, &target).map_err(|e| format!("复制可执行文件失败：{}", e))?;
    }

    #[cfg(target_os = "windows")]
    {
        create_windows_shortcuts(&target, create_desktop_shortcut)?;
    }
    #[cfg(target_os = "linux")]
    {
        set_executable(&target)?;
        create_linux_desktop_entry(&target, create_desktop_shortcut)?;
    }
    Ok(format!("已安装至 {}（原便携版可继续独立运行）", target.display()))
}

/// 卸载用户本地安装副本及快捷方式（不影响便携版）。
pub fn uninstall_locally() -> Result<String, String> {
    let target = default_install_path()?;
    let current = std::env::current_exe().ok();
    let is_self = current
        .and_then(|c| c.canonicalize().ok())
        .zip(target.canonicalize().ok())
        .map_or(false, |(a, b)| a == b);
    if is_self {
        return Err("当前正从本地安装目录运行，请退出后删除或从便携版执行卸载".to_string());
    }
    if target.exists() {
        fs::remove_file(&target).map_err(|e| format!("移除本地程序失败：{}", e))?;
    }

    #[cfg(target_os = "windows")]
    {
        if let Ok(profile) = std::env::var("USERPROFILE") {
            let desktop_lnk = PathBuf::from(&profile).join("Desktop").join("RM Motor Studio.lnk");
            let _ = fs::remove_file(desktop_lnk);
        }
        if let Ok(appdata) = std::env::var("APPDATA") {
            let start_lnk = PathBuf::from(&appdata)
                .join("Microsoft\\Windows\\Start Menu\\Programs\\RM Motor Studio.lnk");
            let _ = fs::remove_file(start_lnk);
        }
    }
    #[cfg(target_os = "linux")]
    {
        if let Ok(home) = std::env::var("HOME") {
            let _ = fs::remove_file(
                PathBuf::from(&home).join(".local/share/applications/rm-motor-studio.desktop"),
            );
            let _ = fs::remove_file(PathBuf::from(&home).join("Desktop/rm-motor-studio.desktop"));
        }
    }
    Ok("已移除本地安装副本与快捷方式".to_string())
}

/// 从 GitHub Releases 检查最新版本并匹配当前平台（Windows / Linux）可下载资产。
pub fn check_for_updates() -> Result<UpdateCheckResult, String> {
    let resp = ureq::get(GITHUB_LATEST_RELEASE_API)
        .set("User-Agent", "RM-Motor-Studio-Updater")
        .set("Accept", "application/vnd.github+json")
        .call()
        .map_err(|e| format!("检查更新失败（请确认网络可访问 GitHub）：{}", e))?;
    let rel: GhRelease = resp
        .into_json()
        .map_err(|e| format!("解析 Release 响应失败：{}", e))?;

    let matched = pick_platform_asset(&rel.assets);
    let latest = rel.tag_name.trim_start_matches(['v', 'V']).to_string();
    Ok(UpdateCheckResult {
        current_version: APP_VERSION.to_string(),
        latest_version: latest.clone(),
        has_update: is_newer_version(APP_VERSION, &latest),
        release_url: rel.html_url,
        notes: rel.body.unwrap_or_default(),
        asset_name: matched.map(|a| a.name.clone()),
        download_url: matched.map(|a| a.browser_download_url.clone()),
    })
}

fn pick_platform_asset(assets: &[GhAsset]) -> Option<&GhAsset> {
    #[cfg(target_os = "windows")]
    {
        assets
            .iter()
            .find(|a| {
                let n = a.name.to_lowercase();
                n.ends_with(".exe") && !n.contains("setup") && (n.contains("portable") || n.contains("rust"))
            })
            .or_else(|| {
                assets
                    .iter()
                    .find(|a| {
                        let n = a.name.to_lowercase();
                        n.ends_with(".exe") && !n.contains("setup")
                    })
            })
    }
    #[cfg(target_os = "linux")]
    {
        assets
            .iter()
            .find(|a| {
                let n = a.name.to_lowercase();
                n.contains("linux") && (n.ends_with("appimage") || !n.ends_with(".deb"))
            })
            .or_else(|| assets.iter().find(|a| a.name.to_lowercase().contains("linux")))
    }
    #[cfg(not(any(target_os = "windows", target_os = "linux")))]
    {
        let _ = assets;
        None
    }
}

/// 下载指定 URL 的新版本二进制并安全替换当前运行程序后拉起新版本。
pub fn download_and_apply_update(download_url: &str) -> Result<String, String> {
    let current = std::env::current_exe().map_err(|e| format!("无法获取当前程序路径：{}", e))?;
    let tmp_path = current.with_extension("new");
    let resp = ureq::get(download_url)
        .set("User-Agent", "RM-Motor-Studio-Updater")
        .call()
        .map_err(|e| format!("下载更新失败：{}", e))?;
    let mut reader = resp.into_reader();
    let mut out = fs::File::create(&tmp_path).map_err(|e| format!("创建临时文件失败：{}", e))?;
    io::copy(&mut reader, &mut out).map_err(|e| format!("写入更新文件失败：{}", e))?;
    drop(out);

    #[cfg(target_os = "windows")]
    {
        let old_path = current.with_extension("old");
        let _ = fs::remove_file(&old_path);
        fs::rename(&current, &old_path).map_err(|e| format!("备份旧版本失败：{}", e))?;
        if let Err(e) = fs::rename(&tmp_path, &current) {
            let _ = fs::rename(&old_path, &current);
            return Err(format!("替换新版本失败：{}", e));
        }
    }
    #[cfg(not(target_os = "windows"))]
    {
        set_executable(&tmp_path)?;
        fs::rename(&tmp_path, &current).map_err(|e| format!("替换新版本失败：{}", e))?;
    }

    Command::new(&current)
        .spawn()
        .map_err(|e| format!("启动新版本失败：{}", e))?;
    Ok("新版本下载并替换完成，正在重启应用".to_string())
}

#[cfg(target_os = "windows")]
fn create_windows_shortcuts(target: &Path, desktop: bool) -> Result<(), String> {
    let exe_str = target.display().to_string().replace('\'', "''");
    let dir_str = target
        .parent()
        .map(|p| p.display().to_string())
        .unwrap_or_default()
        .replace('\'', "''");
    let mut script = String::from("$ws = New-Object -ComObject WScript.Shell;");
    if let Ok(appdata) = std::env::var("APPDATA") {
        let start_lnk = format!(
            "{}\\Microsoft\\Windows\\Start Menu\\Programs\\RM Motor Studio.lnk",
            appdata
        )
        .replace('\'', "''");
        script.push_str(&format!(
            "$s=$ws.CreateShortcut('{}');$s.TargetPath='{}';$s.WorkingDirectory='{}';$s.IconLocation='{},0';$s.Save();",
            start_lnk, exe_str, dir_str, exe_str
        ));
    }
    if desktop {
        if let Ok(profile) = std::env::var("USERPROFILE") {
            let desk_lnk = format!("{}\\Desktop\\RM Motor Studio.lnk", profile).replace('\'', "''");
            script.push_str(&format!(
                "$d=$ws.CreateShortcut('{}');$d.TargetPath='{}';$d.WorkingDirectory='{}';$d.IconLocation='{},0';$d.Save();",
                desk_lnk, exe_str, dir_str, exe_str
            ));
        }
    }
    let status = Command::new("powershell")
        .args(["-NoProfile", "-WindowStyle", "Hidden", "-Command", &script])
        .status()
        .map_err(|e| format!("创建快捷方式失败：{}", e))?;
    if !status.success() {
        return Err("PowerShell 创建快捷方式返回非零状态".to_string());
    }
    Ok(())
}

#[cfg(not(target_os = "windows"))]
fn set_executable(path: &Path) -> Result<(), String> {
    use std::os::unix::fs::PermissionsExt;
    let mut perms = fs::metadata(path)
        .map_err(|e| format!("读取权限失败：{}", e))?
        .permissions();
    perms.set_mode(0o755);
    fs::set_permissions(path, perms).map_err(|e| format!("设置可执行权限失败：{}", e))
}

#[cfg(target_os = "linux")]
fn create_linux_desktop_entry(target: &Path, desktop: bool) -> Result<(), String> {
    let home = std::env::var("HOME").map_err(|_| "无法读取 HOME 环境变量".to_string())?;
    let apps_dir = PathBuf::from(&home).join(".local/share/applications");
    fs::create_dir_all(&apps_dir).map_err(|e| format!("创建应用菜单目录失败：{}", e))?;
    let entry = format!(
        "[Desktop Entry]\nType=Application\nName=RM Motor Studio\nComment=Just A Frame USB-CAN Multi-Motor Studio\nExec=\"{}\"\nTerminal=false\nCategories=Development;Utility;\n",
        target.display()
    );
    let menu_file = apps_dir.join("rm-motor-studio.desktop");
    fs::write(&menu_file, &entry).map_err(|e| format!("写入 desktop 文件失败：{}", e))?;
    if desktop {
        let desk_dir = PathBuf::from(&home).join("Desktop");
        if desk_dir.exists() {
            let desk_file = desk_dir.join("rm-motor-studio.desktop");
            let _ = fs::write(&desk_file, &entry);
            let _ = set_executable(&desk_file);
        }
    }
    Ok(())
}
