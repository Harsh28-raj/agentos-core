//! Asks the WebView to draw on the dedicated graphics card when the computer has one (SPEC-P1.10c).
//! With a single GPU the request changes nothing.

#[cfg(windows)]
const ARGUMENTS_VARIABLE: &str = "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS";
#[cfg(any(windows, test))]
const HIGH_PERFORMANCE_GPU: &str = "--force_high_performance_gpu";

/// Must run first in `run()`: WebView2 reads the variable when the first window is created. One variable covers
/// every window; WebView2 refuses windows of one app that start with different arguments.
#[cfg(windows)]
pub fn prefer_dedicated() {
    let arguments = with_high_performance(std::env::var(ARGUMENTS_VARIABLE).ok());
    // SAFETY: called at the start of `run()`, before the shell starts any other thread.
    unsafe { std::env::set_var(ARGUMENTS_VARIABLE, arguments) };
}

#[cfg(not(windows))]
pub fn prefer_dedicated() {}

/// Keeps arguments the user already set and adds ours once.
#[cfg(any(windows, test))]
fn with_high_performance(existing: Option<String>) -> String {
    match existing.filter(|arguments| !arguments.trim().is_empty()) {
        Some(arguments) if arguments.split_whitespace().any(|a| a == HIGH_PERFORMANCE_GPU) => arguments,
        Some(arguments) => format!("{arguments} {HIGH_PERFORMANCE_GPU}"),
        None => HIGH_PERFORMANCE_GPU.to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn adds_the_request_once_and_keeps_existing_arguments() {
        assert_eq!(with_high_performance(None), HIGH_PERFORMANCE_GPU);
        assert_eq!(with_high_performance(Some(" ".into())), HIGH_PERFORMANCE_GPU);
        let combined = with_high_performance(Some("--lang=en".into()));
        assert_eq!(combined, format!("--lang=en {HIGH_PERFORMANCE_GPU}"));
        assert_eq!(with_high_performance(Some(combined.clone())), combined);
    }
}
