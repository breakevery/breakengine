use breakengine_cli::entry::{Args, Production, execute, finish};
fn main() {
    finish(Args::parse().and_then(|args| execute(args, Production)));
}
