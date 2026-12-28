"""Single user-facing CLI. Historical experiments remain separate."""

import argparse
from phase3.qa import Service
from phase3.resources import new_run, save


def main():
    parser = argparse.ArgumentParser(description="VersionRAG · Pydantic 1.10.15 / 2.10.6")
    parser.add_argument("question")
    parser.add_argument("--target-version", help="目标 Pydantic 版本，例如 1、V2、2.10.6")
    parser.add_argument("--model", choices=("q2", "q3"))
    parser.add_argument("--strategy", choices=["A", "B", "C"])
    parser.add_argument(
        "--sources", action="store_true", help="额外列出检索窗口原文（包含未被引用的候选）"
    )
    parser.add_argument("--no-tools", action="store_true", help="禁用确定性名称映射")
    parser.add_argument("--trace", help="用新的编号目录保留运行记录，例如 110-demo")
    args = parser.parse_args()
    folder = new_run(args.trace) if args.trace else None
    try:
        app = Service()
    except Exception as exc:
        parser.exit(1, f"本地检索服务初始化失败（{type(exc).__name__}），请检查模型和数据库。\n")
    try:
        result = app.answer(
            args.question,
            args.model,
            args.strategy,
            not args.no_tools,
            target_version=args.target_version,
        )
        print(result["visible"])
        if args.sources and result.get("items"):
            print("\n本次检索窗口原文，未必均支持回答")
            for i, x in enumerate(result["items"], 1):
                print(f"[{i}] {x['tag']} {x['heading']}\n{x['url']}\n{x['text']}")
        if folder:
            save(folder / "response.json", result)
    finally:
        app.engine.db.close()


if __name__ == "__main__":
    main()
