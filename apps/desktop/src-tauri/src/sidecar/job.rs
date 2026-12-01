//! Kill the backend's whole process tree, even if the shell itself crashes (FINAL_PLAN §4 "Lifecycle").
//! Windows: a Job Object with KILL_ON_JOB_CLOSE; closing the handle (shell exit) or `terminate()` ends every process
//! in it. Elsewhere this is a no-op: the backend exits when its stdin closes (`--exit-with-parent`).

#[cfg(windows)]
mod imp {
    use std::io;
    use std::os::windows::io::RawHandle;

    use windows_sys::Win32::Foundation::{CloseHandle, HANDLE};
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation, SetInformationJobObject,
        TerminateJobObject,
    };

    pub struct Job(HANDLE);

    // SAFETY: a job handle is a kernel object handle; it may be used and closed from any thread.
    unsafe impl Send for Job {}
    unsafe impl Sync for Job {}

    impl Job {
        pub fn new() -> io::Result<Self> {
            // SAFETY: null attributes and name are allowed; the handle is checked before use.
            let handle = unsafe { CreateJobObjectW(std::ptr::null(), std::ptr::null()) };
            if handle.is_null() {
                return Err(io::Error::last_os_error());
            }
            let job = Job(handle);
            // SAFETY: a zeroed JOBOBJECT_EXTENDED_LIMIT_INFORMATION is a valid "no limits" value.
            let mut info: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = unsafe { std::mem::zeroed() };
            info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
            // SAFETY: `info` lives for the call and the size matches the struct.
            let ok = unsafe {
                SetInformationJobObject(
                    job.0,
                    JobObjectExtendedLimitInformation,
                    (&raw const info).cast(),
                    std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
                )
            };
            if ok == 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(job)
        }

        pub fn assign(&self, process: Option<RawHandle>) -> io::Result<()> {
            let Some(process) = process else { return Ok(()) }; // already exited
            // SAFETY: both handles are valid for the duration of the call.
            if unsafe { AssignProcessToJobObject(self.0, process as HANDLE) } == 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(())
        }

        /// Ends every process in the job (the backend and anything it started).
        pub fn terminate(&self) {
            // SAFETY: valid job handle; failure only means the processes are already gone.
            unsafe { TerminateJobObject(self.0, 1) };
        }
    }

    impl Drop for Job {
        fn drop(&mut self) {
            // SAFETY: we own the handle; closing it kills remaining processes (KILL_ON_JOB_CLOSE).
            unsafe { CloseHandle(self.0) };
        }
    }
}

#[cfg(not(windows))]
mod imp {
    pub struct Job;

    impl Job {
        pub fn new() -> std::io::Result<Self> {
            Ok(Job)
        }

        pub fn assign(&self, _process: Option<u32>) -> std::io::Result<()> {
            Ok(())
        }

        pub fn terminate(&self) {}
    }
}

pub use imp::Job;

/// What `Job::assign` needs from a child on this OS.
#[cfg(windows)]
pub fn process_ref(child: &tokio::process::Child) -> Option<std::os::windows::io::RawHandle> {
    child.raw_handle()
}

#[cfg(not(windows))]
pub fn process_ref(child: &tokio::process::Child) -> Option<u32> {
    child.id()
}
