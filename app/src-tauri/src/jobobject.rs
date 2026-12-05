#[cfg(not(windows))]
pub(crate) use platform::JobObject;
#[cfg(windows)]
pub(crate) use windows::JobObject;

#[cfg(not(windows))]
mod platform {
    use std::io;
    use tokio::process::Child;

    pub(crate) struct JobObject;

    impl JobObject {
        pub(crate) fn attach(_: &Child) -> io::Result<Self> {
            Ok(Self)
        }
    }
}

#[cfg(windows)]
mod windows {
    use std::{
        io,
        mem::size_of,
        os::windows::io::{AsRawHandle, FromRawHandle, OwnedHandle},
        ptr::null,
    };
    use tokio::process::Child;
    use windows_sys::Win32::System::JobObjects::{
        AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
        JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectExtendedLimitInformation,
        SetInformationJobObject,
    };

    pub(crate) struct JobObject {
        _handle: OwnedHandle,
    }

    impl JobObject {
        pub(crate) fn attach(child: &Child) -> io::Result<Self> {
            let process = child
                .raw_handle()
                .ok_or_else(|| io::Error::other("child process handle is unavailable"))?;

            // Both optional pointers are null. A successful call returns a new owned handle.
            let job = unsafe { CreateJobObjectW(null(), null()) };
            if job.is_null() {
                return Err(io::Error::last_os_error());
            }
            // SAFETY: the job handle was just created and has no other owner.
            let job = unsafe { OwnedHandle::from_raw_handle(job) };
            let mut limits = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
            limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;

            // SAFETY: the handle is live and the buffer matches its information class.
            let configured = unsafe {
                SetInformationJobObject(
                    job.as_raw_handle(),
                    JobObjectExtendedLimitInformation,
                    (&raw const limits).cast(),
                    size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
                )
            };
            if configured == 0 {
                return Err(io::Error::last_os_error());
            }

            // SAFETY: child and job retain ownership of their live handles during the call.
            if unsafe { AssignProcessToJobObject(job.as_raw_handle(), process) } == 0 {
                return Err(io::Error::last_os_error());
            }

            Ok(Self { _handle: job })
        }
    }
}
