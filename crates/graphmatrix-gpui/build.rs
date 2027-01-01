fn main() {
    if std::env::var("CARGO_CFG_TARGET_OS").as_deref() == Ok("windows") {
        println!("cargo:rerun-if-changed=graphmatrix.rc");
        println!("cargo:rerun-if-changed=../../assets/icon.ico");
        // Resource ID 1 is what GPUI's Windows backend loads for the window icon.
        embed_resource::compile("graphmatrix.rc", embed_resource::NONE)
            .manifest_optional()
            .unwrap();
    }
}
