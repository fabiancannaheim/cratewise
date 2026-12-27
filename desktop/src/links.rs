//! Which addresses open in Cratewise's window and which in the normal browser.

use std::time::{SystemTime, UNIX_EPOCH};

use tauri::Url;

/// Our start page and our own backend. Another port on this computer is not ours.
pub fn stays_inside(url: &Url, server: Option<&Url>) -> bool {
    let start_page = url.scheme() == "tauri"
        || (url.scheme() == "http" && url.host_str() == Some("tauri.localhost"));
    start_page || server.is_some_and(|s| s.origin() == url.origin()) || url.scheme() == "blob"
}

/// Only web pages; never files or programs.
pub fn may_open_outside(url: &Url) -> bool {
    matches!(url.scheme(), "http" | "https") && url.host_str().is_some()
}

/// The start page under an address the window hasn't seen: versions before D-069 let it keep
/// the page, and it then showed the old program after an update.
pub fn fresh(mut server: Url) -> Url {
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|t| t.as_secs())
        .unwrap_or(0);
    server.set_query(Some(&format!("start={now}")));
    server
}

#[cfg(test)]
mod tests {
    use super::*;

    fn url(s: &str) -> Url {
        Url::parse(s).unwrap()
    }

    #[test]
    fn only_our_own_pages_stay_inside() {
        let server = url("http://127.0.0.1:8765");
        assert!(stays_inside(
            &url("http://127.0.0.1:8765/#/genres"),
            Some(&server)
        ));
        assert!(stays_inside(&url("tauri://localhost/index.html"), None));
        assert!(!stays_inside(&url("http://127.0.0.1:9999/"), Some(&server)));
        assert!(!stays_inside(
            &url("http://127.0.0.1:8765@evil.example/"),
            Some(&server)
        ));
        assert!(!stays_inside(
            &url("https://accounts.spotify.com/authorize"),
            Some(&server)
        ));
    }

    #[test]
    fn only_web_pages_open_outside() {
        assert!(may_open_outside(&url("https://www.beatport.com/")));
        assert!(!may_open_outside(&url(
            "file:///C:/Windows/System32/calc.exe"
        )));
        assert!(!may_open_outside(&url("ms-settings:display")));
        assert!(!may_open_outside(&url("javascript:alert(1)")));
    }
    #[test]
    fn the_start_page_gets_a_new_address_and_stays_inside() {
        let server = url("http://127.0.0.1:8765");
        let page = fresh(server.clone());
        assert!(page.as_str().starts_with("http://127.0.0.1:8765/?start="));
        assert!(stays_inside(&page, Some(&server)));
    }
}
