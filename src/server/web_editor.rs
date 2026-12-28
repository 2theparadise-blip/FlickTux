//! Embedded Web Matrix Editor Server for FlickTux (Phase 4).
//! Uses tiny_http for an ultra-lightweight (~0.5MB footprint) HTTP server
//! serving the single-page HTML ver. 0.09 matrix editor and REST APIs.

use std::io::Read;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread;

use serde::Serialize;
use tiny_http::{Header, Method, Response, Server, StatusCode};

use crate::core::config::Config;
use crate::core::keymap::{
    default_custom_dir, load_preset, save_custom_preset, validate_preset_id, Preset, PRESET_IDS,
};

pub const INDEX_HTML: &str = include_str!("../../web/index.html");
const MAX_BODY_BYTES: u64 = 1024 * 1024; // 1 MiB limit for preset uploads

#[derive(Serialize)]
pub struct PresetSummary {
    pub id: String,
    pub name: String,
    pub rows: usize,
    pub cols: usize,
}

#[allow(dead_code)]
#[derive(Serialize)]
pub struct ApiResponse<T: Serialize> {
    pub ok: bool,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub data: Option<T>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

fn json_error(msg: impl Into<String>) -> String {
    serde_json::to_string(&serde_json::json!({ "error": msg.into() }))
        .unwrap_or_else(|_| r#"{"error":"internal serialization error"}"#.to_string())
}

fn json_ok(msg: impl Into<String>) -> String {
    serde_json::to_string(&serde_json::json!({ "ok": true, "message": msg.into() }))
        .unwrap_or_else(|_| r#"{"ok":true}"#.to_string())
}

/// Pure request handler routing REST APIs and static assets using the default user custom preset dir.
pub fn handle_request(method: &Method, path: &str, body: &str) -> (u16, &'static str, String) {
    let dir = default_custom_dir();
    handle_request_with_dir(method, path, body, &dir)
}

/// Request handler with an injectable custom preset directory (used by tests to avoid repo mutations).
pub fn handle_request_with_dir(
    method: &Method,
    path: &str,
    body: &str,
    custom_dir: &Path,
) -> (u16, &'static str, String) {
    match (method, path) {
        // Static HTML
        (Method::Get, "/") | (Method::Get, "/index.html") => {
            (200, "text/html; charset=utf-8", INDEX_HTML.to_string())
        }

        // GET /api/presets
        (Method::Get, "/api/presets") => {
            let mut list = Vec::new();
            for id in &PRESET_IDS {
                if let Ok(p) = load_preset(id, Some(custom_dir)) {
                    list.push(PresetSummary {
                        id: p.id,
                        name: p.name,
                        rows: p.rows,
                        cols: p.cols,
                    });
                }
            }
            match serde_json::to_string(&list) {
                Ok(json) => (200, "application/json; charset=utf-8", json),
                Err(e) => (500, "application/json", json_error(e.to_string())),
            }
        }

        // GET /api/presets/:id
        (Method::Get, p) if p.starts_with("/api/presets/") => {
            let id = p.trim_start_matches("/api/presets/");
            if let Err(e) = validate_preset_id(id) {
                return (400, "application/json", json_error(e));
            }
            match load_preset(id, Some(custom_dir)) {
                Ok(preset) => match serde_json::to_string(&preset) {
                    Ok(json) => (200, "application/json; charset=utf-8", json),
                    Err(e) => (500, "application/json", json_error(e.to_string())),
                },
                Err(e) => (404, "application/json", json_error(e)),
            }
        }

        // GET /api/config
        (Method::Get, "/api/config") => {
            let cfg = Config::load_default();
            match serde_json::to_string(&cfg) {
                Ok(json) => (200, "application/json; charset=utf-8", json),
                Err(e) => (500, "application/json", json_error(e.to_string())),
            }
        }

        // GET /api/devices
        (Method::Get, "/api/devices") => {
            let devs = crate::input::device_scanner::scan_devices().unwrap_or_default();
            match serde_json::to_string(&devs) {
                Ok(json) => (200, "application/json; charset=utf-8", json),
                Err(e) => (500, "application/json", json_error(e.to_string())),
            }
        }

        // POST /api/save
        (Method::Post, "/api/save") => match serde_json::from_str::<Preset>(body) {
            Ok(preset) => {
                if let Err(e) = validate_preset_id(&preset.id) {
                    return (400, "application/json", json_error(e));
                }
                match save_custom_preset(&preset, Some(custom_dir)) {
                    Ok(()) => (
                        200,
                        "application/json",
                        json_ok(format!("Saved preset {}", preset.id)),
                    ),
                    Err(e) => (500, "application/json", json_error(e)),
                }
            }
            Err(e) => (
                400,
                "application/json",
                json_error(format!("Invalid preset JSON: {e}")),
            ),
        },

        // POST /api/reload
        (Method::Post, "/api/reload") => (
            200,
            "application/json",
            json_ok("Reload triggered"),
        ),

        // Not Found
        _ => (404, "text/plain", "Not Found".to_string()),
    }
}

/// Run the Web Matrix Editor HTTP server on the given address (blocking).
pub fn run_server(addr: &str) -> Result<(), Box<dyn std::error::Error>> {
    let server = Server::http(addr).map_err(|e| format!("Failed to bind to {addr}: {e}"))?;
    println!("🐧 FlickTux Web Matrix Editor running on http://{addr}/");

    let running = Arc::new(AtomicBool::new(true));

    for mut request in server.incoming_requests() {
        if !running.load(Ordering::Relaxed) {
            break;
        }

        let url = request.url().to_string();
        let method = request.method().clone();

        let path = url.split('?').next().unwrap_or("/");

        let mut body = String::new();
        if method == Method::Post || method == Method::Put {
            let mut limited = request.as_reader().take(MAX_BODY_BYTES + 1);
            if limited.read_to_string(&mut body).is_err() {
                let resp = Response::from_string(json_error("Invalid UTF-8 request body"))
                    .with_status_code(StatusCode(400))
                    .with_header(header("Content-Type", "application/json"));
                let _ = request.respond(resp);
                continue;
            }
            if body.len() as u64 > MAX_BODY_BYTES {
                let resp = Response::from_string(json_error("Request body too large"))
                    .with_status_code(StatusCode(413))
                    .with_header(header("Content-Type", "application/json"));
                let _ = request.respond(resp);
                continue;
            }
        }

        let (status, content_type, response_body) = handle_request(&method, path, &body);

        let response = Response::from_string(response_body)
            .with_status_code(StatusCode(status))
            .with_header(header("Content-Type", content_type));

        let _ = request.respond(response);
    }

    Ok(())
}

/// Spawn the Web Matrix Editor HTTP server in a background thread.
pub fn spawn_server(addr: String) -> thread::JoinHandle<()> {
    thread::spawn(move || {
        if let Err(e) = run_server(&addr) {
            eprintln!("Web server error: {e}");
        }
    })
}

fn header(name: &str, val: &str) -> Header {
    Header::from_bytes(name.as_bytes(), val.as_bytes()).expect("valid header")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_html_embedded_and_valid() {
        assert!(INDEX_HTML.contains("<!DOCTYPE html>"));
        assert!(INDEX_HTML.contains("FlickTux"));
        assert!(INDEX_HTML.contains("Web Matrix Editor"));
        assert!(INDEX_HTML.contains("presetSelect"));
    }

    #[test]
    fn test_presets_summary_generation() {
        let mut list = Vec::new();
        for id in &PRESET_IDS {
            let p = load_preset(id, None).expect("embedded preset load");
            list.push(PresetSummary {
                id: p.id,
                name: p.name,
                rows: p.rows,
                cols: p.cols,
            });
        }
        assert_eq!(list.len(), PRESET_IDS.len());
        let json = serde_json::to_string(&list).expect("serialize summary");
        assert!(json.contains("google"));
        assert!(json.contains("iphone"));
    }

    struct TempDirGuard(std::path::PathBuf);
    impl TempDirGuard {
        fn new(tag: &str) -> Self {
            let unique = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos();
            let dir = std::env::temp_dir().join(format!(
                "flktux-test-{}-{}-{}",
                tag,
                std::process::id(),
                unique
            ));
            std::fs::create_dir_all(&dir).expect("create temp test dir");
            Self(dir)
        }
        fn path(&self) -> &Path {
            &self.0
        }
    }
    impl Drop for TempDirGuard {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn test_handle_request_endpoints() {
        let tmp = TempDirGuard::new("endpoints");

        // GET /
        let (status, ctype, body) = handle_request_with_dir(&Method::Get, "/", "", tmp.path());
        assert_eq!(status, 200);
        assert_eq!(ctype, "text/html; charset=utf-8");
        assert!(body.contains("Web Matrix Editor"));

        // GET /api/presets
        let (status, ctype, body) =
            handle_request_with_dir(&Method::Get, "/api/presets", "", tmp.path());
        assert_eq!(status, 200);
        assert!(ctype.contains("application/json"));
        assert!(body.contains("google"));
        assert!(body.contains("iphone"));

        // GET /api/presets/google
        let (status, ctype, body) =
            handle_request_with_dir(&Method::Get, "/api/presets/google", "", tmp.path());
        assert_eq!(status, 200);
        assert!(ctype.contains("application/json"));
        assert!(body.contains("\"id\":\"google\""));

        // GET /api/presets/nonexistent
        let (status, _, _) =
            handle_request_with_dir(&Method::Get, "/api/presets/nonexistent", "", tmp.path());
        assert_eq!(status, 404);

        // GET /api/config
        let (status, ctype, body) =
            handle_request_with_dir(&Method::Get, "/api/config", "", tmp.path());
        assert_eq!(status, 200);
        assert!(ctype.contains("application/json"));
        assert!(body.contains("flick_threshold_px"));

        // POST /api/reload
        let (status, _, body) =
            handle_request_with_dir(&Method::Post, "/api/reload", "", tmp.path());
        assert_eq!(status, 200);
        assert!(body.contains("ok"));

        // POST /api/save (invalid json)
        let (status, _, body) =
            handle_request_with_dir(&Method::Post, "/api/save", "invalid", tmp.path());
        assert_eq!(status, 400);
        assert!(body.contains("error"));

        // POST /api/save (valid preset json) writes only to isolated temp dir
        let google_preset = load_preset("google", None).unwrap();
        let preset_json = serde_json::to_string(&google_preset).unwrap();
        let (status, _, body) =
            handle_request_with_dir(&Method::Post, "/api/save", &preset_json, tmp.path());
        assert_eq!(status, 200);
        assert!(body.contains("Saved preset google"));
        assert!(tmp.path().join("google.json").is_file());
    }

    #[test]
    fn test_path_traversal_rejected() {
        let tmp = TempDirGuard::new("traversal");

        // GET with path traversal
        let (status, ctype, body) = handle_request_with_dir(
            &Method::Get,
            "/api/presets/../../etc/passwd",
            "",
            tmp.path(),
        );
        assert_eq!(status, 400);
        assert!(ctype.contains("application/json"));
        let parsed: serde_json::Value = serde_json::from_str(&body).expect("valid error JSON");
        assert!(parsed.get("error").is_some());

        // POST /api/save with path traversal preset ID
        let mut evil_preset = load_preset("google", None).unwrap();
        evil_preset.id = "../evil".to_string();
        let evil_json = serde_json::to_string(&evil_preset).unwrap();
        let (status, ctype, body) =
            handle_request_with_dir(&Method::Post, "/api/save", &evil_json, tmp.path());
        assert_eq!(status, 400);
        assert!(ctype.contains("application/json"));
        let parsed: serde_json::Value = serde_json::from_str(&body).expect("valid error JSON");
        assert!(parsed.get("error").is_some());
    }
}
