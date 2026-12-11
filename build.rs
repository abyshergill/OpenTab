// Embeds the application icon and version info into OpenTab.exe on Windows.
// On macOS and Linux this does nothing: the icon is added by the scripts in
// Create_Binaries/ (.app bundle / .desktop entry) and set at runtime.
fn main() {
    println!("cargo:rerun-if-changed=assets/icon.ico");
    #[cfg(windows)]
    {
        let mut res = winresource::WindowsResource::new();
        res.set_icon("assets/icon.ico")
            .set("ProductName", "OpenTab")
            .set("FileDescription", "OpenTab statistical workbench")
            .set("CompanyName", "abyshergill")
            .set("LegalCopyright", "github.com/abyshergill/OpenTab");
        if let Err(e) = res.compile() {
            println!("cargo:warning=could not embed the Windows icon: {e}");
        }
    }
}
