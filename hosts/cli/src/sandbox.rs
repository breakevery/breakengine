//! Windows-only launch adapter. Build the restricted token and job before
//! untrusted code can run. No global ACL or firewall changes.
use crate::codec::Json;
use host_api::{Codec, Result, error};
use std::{
    ffi::{OsStr, c_void},
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    mem::{size_of, size_of_val},
    os::windows::{
        ffi::OsStrExt,
        fs::OpenOptionsExt,
        io::{AsRawHandle, FromRawHandle, OwnedHandle},
    },
    path::{Path, PathBuf},
    ptr::{null, null_mut},
    sync::mpsc,
    thread,
    time::{Duration, SystemTime, UNIX_EPOCH},
};
use windows_sys::Win32::{
    Foundation::{HANDLE, HANDLE_FLAG_INHERIT, LocalFree, SetHandleInformation, WAIT_OBJECT_0},
    Security::{
        Authorization::{
            ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW,
            SDDL_REVISION_1,
        },
        EqualSid, FreeSid, GetTokenInformation,
        Isolation::{
            CreateAppContainerProfile, DeleteAppContainerProfile,
            DeriveAppContainerSidFromAppContainerName,
        },
        PSID, SECURITY_ATTRIBUTES, SECURITY_CAPABILITIES, TOKEN_APPCONTAINER_INFORMATION,
        TOKEN_GROUPS, TOKEN_INFORMATION_CLASS, TOKEN_QUERY, TOKEN_USER, TokenAppContainerSid,
        TokenCapabilities, TokenIsAppContainer, TokenUser,
    },
    Storage::FileSystem::{CreateDirectoryW, FILE_SHARE_READ},
    System::{JobObjects::*, Pipes::CreatePipe, Threading::*},
};

pub const MEMORY_LIMIT: usize = 128 * 1024 * 1024;
pub const WIRE_LIMIT: usize = 16 * 1024;

fn wide(s: impl AsRef<OsStr>) -> Vec<u16> {
    s.as_ref().encode_wide().chain([0]).collect()
}
fn failure(point: &str) -> host_api::Error {
    error(
        "ISOLATION_UNAVAILABLE",
        format!(
            "{point} win32={}",
            std::io::Error::last_os_error().raw_os_error().unwrap_or(0)
        ),
    )
}
fn check(ok: i32, at: &str) -> Result<()> {
    if ok == 0 { Err(failure(at)) } else { Ok(()) }
}

// These RAII wrappers own exactly one Win32 allocation of the indicated kind.
struct Sid(PSID);
impl Drop for Sid {
    fn drop(&mut self) {
        unsafe {
            FreeSid(self.0);
        }
    }
}
struct Local(*mut c_void);
impl Drop for Local {
    fn drop(&mut self) {
        unsafe {
            LocalFree(self.0);
        }
    }
}

struct Profile(Vec<u16>);
impl Profile {
    fn temporary(name: &str) -> Result<(Self, Sid)> {
        let key = wide(name);
        let mut sid = null_mut();
        // SAFETY: use a fresh sandbox name. Never reuse or remove an existing profile.
        let hr = unsafe {
            CreateAppContainerProfile(
                key.as_ptr(),
                key.as_ptr(),
                key.as_ptr(),
                null(),
                0,
                &mut sid,
            )
        };
        if hr < 0 || sid.is_null() {
            return Err(error(
                "ISOLATION_UNAVAILABLE",
                format!("temporary profile {hr}"),
            ));
        }
        Ok((Self(key), Sid(sid)))
    }
}
impl Drop for Profile {
    fn drop(&mut self) {
        // SAFETY: our own profile, created successfully in temporary().
        unsafe {
            DeleteAppContainerProfile(self.0.as_ptr());
        }
    }
}
fn derive_sid(name: &str) -> Result<Sid> {
    let mut sid = null_mut();
    // SAFETY: the name is nul-terminated and sid is an out parameter.
    let hr = unsafe { DeriveAppContainerSidFromAppContainerName(wide(name).as_ptr(), &mut sid) };
    if hr < 0 || sid.is_null() {
        return Err(error(
            "ISOLATION_UNAVAILABLE",
            format!("container sid {hr}"),
        ));
    }
    Ok(Sid(sid))
}

fn sid_text(sid: PSID) -> Result<String> {
    let mut ptr = null_mut();
    // SAFETY: SID points into a live token buffer or a derived allocation.
    unsafe {
        check(ConvertSidToStringSidW(sid, &mut ptr), "format sid")?;
        let _alloc = Local(ptr.cast());
        let mut len = 0;
        while *ptr.add(len) != 0 {
            len += 1;
        }
        Ok(String::from_utf16_lossy(std::slice::from_raw_parts(
            ptr, len,
        )))
    }
}

fn token(process: HANDLE) -> Result<OwnedHandle> {
    let mut handle = null_mut();
    // SAFETY: the process is live and a successful call returns an owned token.
    unsafe {
        check(
            OpenProcessToken(process, TOKEN_QUERY, &mut handle),
            "query process token",
        )?;
        Ok(OwnedHandle::from_raw_handle(handle))
    }
}

fn info(token: &OwnedHandle, kind: TOKEN_INFORMATION_CLASS) -> Result<Vec<usize>> {
    let mut needed = 0;
    // SAFETY: query length first, then use pointer-aligned storage.
    unsafe {
        GetTokenInformation(token.as_raw_handle(), kind, null_mut(), 0, &mut needed);
        if needed == 0 || needed > 65536 {
            return Err(failure("token length"));
        }
        let mut memory = vec![0usize; (needed as usize).div_ceil(size_of::<usize>())];
        check(
            GetTokenInformation(
                token.as_raw_handle(),
                kind,
                memory.as_mut_ptr().cast(),
                needed,
                &mut needed,
            ),
            "read token",
        )?;
        Ok(memory)
    }
}

fn verify(process: HANDLE, job: HANDLE, sid: PSID) -> Result<()> {
    let child = token(process)?;
    let isolated = info(&child, TokenIsAppContainer)?;
    let groups = info(&child, TokenCapabilities)?;
    let identity = info(&child, TokenAppContainerSid)?;
    let mut contained = 0;
    // SAFETY: buffers use the matching token information class and remain alive.
    unsafe {
        check(
            IsProcessInJob(process, job, &mut contained),
            "job membership",
        )?;
        let actual =
            (*identity.as_ptr().cast::<TOKEN_APPCONTAINER_INFORMATION>()).TokenAppContainer;
        if *isolated.as_ptr().cast::<u32>() != 1
            || contained == 0
            || actual.is_null()
            || EqualSid(actual, sid) == 0
            || (*groups.as_ptr().cast::<TOKEN_GROUPS>()).GroupCount != 0
        {
            return Err(error("ISOLATION_UNAVAILABLE", "token or job mismatch"));
        }
    }
    Ok(())
}

fn job() -> Result<OwnedHandle> {
    // SAFETY: anonymous non-inheritable job, initialized extended-limit record.
    unsafe {
        let handle = CreateJobObjectW(null(), null());
        if handle.is_null() {
            return Err(failure("create job"));
        }
        let owner = OwnedHandle::from_raw_handle(handle);
        let mut limit = JOBOBJECT_EXTENDED_LIMIT_INFORMATION::default();
        limit.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            | JOB_OBJECT_LIMIT_PROCESS_MEMORY
            | JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION;
        limit.BasicLimitInformation.ActiveProcessLimit = 1;
        limit.ProcessMemoryLimit = MEMORY_LIMIT;
        check(
            SetInformationJobObject(
                handle,
                JobObjectExtendedLimitInformation,
                (&limit as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
                size_of_val(&limit) as u32,
            ),
            "set job limits",
        )?;
        Ok(owner)
    }
}

pub fn probe() -> Result<()> {
    let _sid = derive_sid("Breakevery.BreakEngine.Probe")?;
    let _job = job()?;
    Ok(())
}

fn pipe() -> Result<(File, File)> {
    let mut rd = null_mut();
    let mut wr = null_mut();
    let attr = SECURITY_ATTRIBUTES {
        nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
        bInheritHandle: 1,
        lpSecurityDescriptor: null_mut(),
    };
    // SAFETY: both ends become distinct owned handles immediately on success.
    unsafe {
        check(CreatePipe(&mut rd, &mut wr, &attr, 32768), "pipe")?;
        Ok((File::from_raw_handle(rd), File::from_raw_handle(wr)))
    }
}

struct Stage(PathBuf);
impl Drop for Stage {
    fn drop(&mut self) {
        // Only release the two paths created by this specific launch.
        let _ = fs::remove_file(self.0.join("provider.exe"));
        let _ = fs::remove_dir(&self.0);
    }
}

fn stage(path: &Path, expected: &str, sid: PSID, tag: &str) -> Result<(Stage, File)> {
    let dir = std::env::temp_dir().join(format!("be-image-{tag}"));
    // SAFETY: TokenUser buffer and self-relative descriptor outlive CreateDirectoryW.
    unsafe {
        let user = info(&token(GetCurrentProcess())?, TokenUser)?;
        let usid = sid_text((*user.as_ptr().cast::<TOKEN_USER>()).User.Sid)?;
        let app = sid_text(sid)?;
        let dacl = wide(format!(
            "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;{usid})(A;OICI;GRGX;;;{app})"
        ));
        let mut p = null_mut();
        check(
            ConvertStringSecurityDescriptorToSecurityDescriptorW(
                dacl.as_ptr(),
                SDDL_REVISION_1,
                &mut p,
                null_mut(),
            ),
            "staging ACL",
        )?;
        let security = Local(p);
        let attr = SECURITY_ATTRIBUTES {
            nLength: size_of::<SECURITY_ATTRIBUTES>() as u32,
            bInheritHandle: 0,
            lpSecurityDescriptor: security.0,
        };
        check(
            CreateDirectoryW(wide(&dir).as_ptr(), &attr),
            "staging directory",
        )?;
    }
    let stage = Stage(dir);
    let exe = stage.0.join("provider.exe");
    let bytes = fs::read(path).map_err(|_| error("ARTIFACT_CHANGED", "read source"))?;
    if Json.sha256(&bytes) != expected {
        return Err(error("ARTIFACT_CHANGED", "before stage"));
    }
    let mut file = File::create_new(&exe).map_err(|_| failure("stage executable"))?;
    file.write_all(&bytes).map_err(|_| failure("write stage"))?;
    drop(file);
    let mut locked = OpenOptions::new()
        .read(true)
        .share_mode(FILE_SHARE_READ)
        .open(&exe)
        .map_err(|_| failure("pin image"))?;
    let mut actual = vec![];
    locked
        .read_to_end(&mut actual)
        .map_err(|_| failure("read pinned image"))?;
    if Json.sha256(&actual) != expected {
        return Err(error("ARTIFACT_CHANGED", "staged executable"));
    }
    Ok((stage, locked))
}

struct Attributes {
    storage: Vec<usize>,
}
impl Attributes {
    fn new(count: u32) -> Result<Self> {
        let mut size = 0;
        // SAFETY: obtain required size for this exact number of attributes.
        unsafe {
            InitializeProcThreadAttributeList(null_mut(), count, 0, &mut size);
            if size == 0 {
                return Err(failure("attribute size"));
            }
            let mut storage = vec![0usize; size.div_ceil(size_of::<usize>())];
            check(
                InitializeProcThreadAttributeList(storage.as_mut_ptr().cast(), count, 0, &mut size),
                "attribute list",
            )?;
            Ok(Self { storage })
        }
    }
    fn ptr(&mut self) -> *mut c_void {
        self.storage.as_mut_ptr().cast()
    }
    fn add<T>(&mut self, attribute: u32, data: &T) -> Result<()> {
        // SAFETY: launch keeps these fixed-size values alive through CreateProcessW.
        unsafe {
            check(
                UpdateProcThreadAttribute(
                    self.ptr(),
                    0,
                    attribute as usize,
                    (data as *const T).cast(),
                    size_of::<T>(),
                    null_mut(),
                    null(),
                ),
                "process attribute",
            )
        }
    }
}
impl Drop for Attributes {
    fn drop(&mut self) {
        unsafe {
            DeleteProcThreadAttributeList(self.ptr());
        }
    }
}

pub struct Child {
    process: OwnedHandle,
    job: OwnedHandle,
    pub pid: u32,
    pipes: Option<(File, File)>,
    _image: File,
    _stage: Stage,
}

impl Child {
    pub fn spawn(source: &Path, digest: &str) -> Result<Self> {
        let tag = format!(
            "{}-{}",
            std::process::id(),
            SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        );
        let (_profile, sid) = Profile::temporary(&format!("Breakevery.BE.{tag}"))?;
        let (staging, image) = stage(source, digest, sid.0, &tag)?;
        let job = job()?;
        let (stdin, send) = pipe()?;
        let (receive, stdout) = pipe()?;
        let capabilities = SECURITY_CAPABILITIES {
            AppContainerSid: sid.0,
            ..Default::default()
        };
        let handles = [stdin.as_raw_handle(), stdout.as_raw_handle()];
        let jobs = [job.as_raw_handle()];
        let mut attrs = Attributes::new(3)?;
        attrs.add(PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, &capabilities)?;
        attrs.add(PROC_THREAD_ATTRIBUTE_HANDLE_LIST, &handles)?;
        attrs.add(PROC_THREAD_ATTRIBUTE_JOB_LIST, &jobs)?;
        let mut si = STARTUPINFOEXW::default();
        si.StartupInfo.cb = size_of_val(&si) as u32;
        si.StartupInfo.dwFlags = STARTF_USESTDHANDLES;
        si.StartupInfo.hStdInput = handles[0];
        si.StartupInfo.hStdOutput = handles[1];
        si.StartupInfo.hStdError = handles[1];
        si.lpAttributeList = attrs.ptr();
        let os = std::env::var("SystemRoot")
            .map_err(|_| error("ISOLATION_UNAVAILABLE", "SystemRoot"))?;
        let app = staging.0.to_string_lossy();
        let environment = wide(format!(
            "APPDATA={app}\0LOCALAPPDATA={app}\0SystemRoot={os}\0TEMP={app}\0TMP={app}\0USERPROFILE={app}\0windir={os}\0"
        ));
        let mut pi = PROCESS_INFORMATION::default();
        let path = wide(staging.0.join("provider.exe"));
        let cwd = wide(&staging.0);
        let mut cmd = wide("provider.exe");
        // SAFETY: live SIDs, attributes, handles, UTF-16 buffers and output structure.
        // Both job membership and the capability list are established at creation.
        unsafe {
            check(
                SetHandleInformation(send.as_raw_handle(), HANDLE_FLAG_INHERIT, 0),
                "hide writer",
            )?;
            check(
                SetHandleInformation(receive.as_raw_handle(), HANDLE_FLAG_INHERIT, 0),
                "hide reader",
            )?;
            check(
                CreateProcessW(
                    path.as_ptr(),
                    cmd.as_mut_ptr(),
                    null(),
                    null(),
                    1,
                    EXTENDED_STARTUPINFO_PRESENT
                        | CREATE_UNICODE_ENVIRONMENT
                        | CREATE_NO_WINDOW
                        | CREATE_SUSPENDED,
                    environment.as_ptr().cast(),
                    cwd.as_ptr(),
                    &si.StartupInfo,
                    &mut pi,
                ),
                "launch suspended",
            )?;
            let process = OwnedHandle::from_raw_handle(pi.hProcess);
            let main = OwnedHandle::from_raw_handle(pi.hThread);
            let child = Self {
                process,
                job,
                pid: pi.dwProcessId,
                pipes: Some((send, receive)),
                _image: image,
                _stage: staging,
            };
            verify(
                child.process.as_raw_handle(),
                child.job.as_raw_handle(),
                sid.0,
            )?;
            if ResumeThread(main.as_raw_handle()) != 1 {
                return Err(failure("resume"));
            }
            Ok(child)
        }
    }
    pub fn wait(&self, ms: u32) -> Option<u32> {
        // SAFETY: a live process handle is held for the full query.
        unsafe {
            if WaitForSingleObject(self.process.as_raw_handle(), ms) != WAIT_OBJECT_0 {
                return None;
            }
            let mut code = 0;
            if GetExitCodeProcess(self.process.as_raw_handle(), &mut code) != 0 {
                Some(code)
            } else {
                None
            }
        }
    }
    pub fn terminate(&self) -> Option<u32> {
        if let Some(code) = self.wait(0) {
            return Some(code);
        }
        // SAFETY: private single-process job. Drop also enforces kill on last close.
        unsafe {
            TerminateJobObject(self.job.as_raw_handle(), 125);
        }
        self.wait(2000)
    }
    pub fn rpc(&mut self, bytes: Vec<u8>, timeout: i64) -> Result<Vec<u8>> {
        if !(1..=WIRE_LIMIT).contains(&bytes.len()) {
            return Err(error("FRAME_LIMIT", "outbound"));
        }
        let (mut send, mut recv) = self
            .pipes
            .take()
            .ok_or_else(|| error("PLUGIN_EXIT", "closed exchange"))?;
        let (tx, rx) = mpsc::sync_channel(1);
        let worker = thread::spawn(move || {
            let io_err = |_: std::io::Error| error("PLUGIN_EXIT", "pipe closed");
            let exchange = (|| {
                send.write_all(&(bytes.len() as u32).to_le_bytes())
                    .map_err(io_err)?;
                send.write_all(&bytes).map_err(io_err)?;
                let mut header = [0; 4];
                recv.read_exact(&mut header).map_err(io_err)?;
                let len = u32::from_le_bytes(header) as usize;
                if !(1..=WIRE_LIMIT).contains(&len) {
                    return Err(error("FRAME_LIMIT", "inbound"));
                }
                let mut reply = vec![0; len];
                recv.read_exact(&mut reply).map_err(io_err)?;
                Ok(reply)
            })();
            let _ = tx.send((exchange, send, recv));
        });
        match rx.recv_timeout(Duration::from_millis(timeout.max(1) as u64)) {
            Ok((result, send, recv)) => {
                self.pipes = Some((send, recv));
                worker.join().map_err(|_| error("PLUGIN_EXIT", "worker"))?;
                result
            }
            Err(_) => {
                self.terminate();
                let _ = worker.join();
                Err(error("PLUGIN_TIMEOUT", "bounded exchange"))
            }
        }
    }
}
impl Drop for Child {
    fn drop(&mut self) {
        self.terminate();
    }
}
