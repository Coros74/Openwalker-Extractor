"""Build pinned DualRip public source for TEST ONLY; never ship its executable."""
from pathlib import Path
import os
import subprocess
import sys


def main():
    src=Path(sys.argv[1]).resolve()/"rust"
    core=Path(sys.argv[2]).resolve()
    build=Path("build-renderer").resolve()
    build.mkdir(exist_ok=True)
    lib=build/"libdualrip_core.rlib"
    cli=build/("DualRip-cli.exe" if os.name=="nt" else "DualRip-cli")
    env={**os.environ,"CARGO_PKG_VERSION":"3.0.0"}
    subprocess.run(["rustc","--edition=2021","-O","--crate-type","rlib","--crate-name","dualrip_core",
                    str(src/"crates/dualrip-core/src/lib.rs"),"-o",str(lib)],check=True,env=env)
    subprocess.run(["rustc","--edition=2021","-O","--extern",f"dualrip_core={lib}",
                    str(src/"crates/dualrip-cli/src/main.rs"),"-o",str(cli)],check=True,env=env)
    subprocess.run([str(cli),"--version"],check=True)
    subprocess.run([sys.executable,"-m","unittest","discover","-s","tests","-p","test_music.py","-v"],
                   check=True,env={**os.environ,"DUALRIP_EXE":str(cli),"OPENWALKER_ROOT":str(core)})


if __name__=="__main__":main()
