import argparse
import os
import sys
import webbrowser
from delivery44.checks import select_models, preflight
from .local import ROOT, HELP, Local, Problem, resources
from .server import Server, ASSETS, STATIC


def configure():
    os.chdir(ROOT)
    os.environ.update(
        VR_RECALL_MODELS=str(select_models()),
        HOME=str(ROOT),
        CUDA_VISIBLE_DEVICES="-1",
        HF_HUB_OFFLINE="1",
        LITELLM_LOCAL_MODEL_COST_MAP="True",
    )


def main():
    configure()
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    try:
        preflight(args.check)
        for name, _ in ASSETS.values():
            if not (STATIC / name).is_file() or not (STATIC / name).stat().st_size:
                raise ValueError(
                    "缺少网页文件 desk43/web/" + name + "，请从原交付目录恢复后重新检查。"
                )
    except (OSError, KeyError, ValueError) as e:
        print(
            (
                str(e)
                if isinstance(e, ValueError)
                else "资源清单不可读，请恢复 delivery44 清单并执行 --check。"
            ),
            file=sys.stderr,
        )
        return 1
    if args.check:
        app = Local()
        try:
            resources(deep=True)
            app.pool.submit(app.initialize).result()
            print("检查通过。已核对离线模型、语料、向量索引、只读数据库及网页资源。")
        except Problem as e:
            print(HELP[e.code], file=sys.stderr)
            return 1
        finally:
            app.close()
        return 0
    try:
        server = Server(args.port)
    except (OSError, OverflowError):
        print("无法打开本地端口，请关闭占用该端口的程序，或使用 --port 8766 重试。")
        return 1
    with server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"VersionRAG   {url}   按 Ctrl+C 停止服务。", flush=True)
        if args.open and not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("正在结束本地服务，等待已启动的推理完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
