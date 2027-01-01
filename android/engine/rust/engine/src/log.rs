//! Lines for the log of the app (`adb logcat -s Murmurink`): numbers and names of steps, never what somebody said or wrote.

#[cfg(target_os = "android")]
pub fn log(line: &str) {
    use std::ffi::{CString, c_char, c_int};

    const INFO: c_int = 4;
    #[link(name = "log")]
    unsafe extern "C" {
        fn __android_log_write(priority: c_int, tag: *const c_char, text: *const c_char) -> c_int;
    }
    let Ok(line) = CString::new(line) else { return };
    // SAFETY: both texts end with a zero and live until the call is over.
    unsafe { __android_log_write(INFO, c"Murmurink".as_ptr(), line.as_ptr()) };
}

#[cfg(not(target_os = "android"))]
pub fn log(line: &str) {
    if std::env::var_os("KHATT_LOG").is_some() {
        eprintln!("{line}");
    }
}
