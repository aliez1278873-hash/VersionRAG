"""Single user-facing CLI. Historical experiments remain separate."""

import argparse
from phase3.qa import Service
from phase3.resources import new_run, save


def main():
    parser = argparse.ArgumentParser(description="VersionRAG · Pydantic 1.10.15 / 2.10.6")
    parser.add_argument("question")
    parser.add_argument("--model", choices=("q2", "q3"))
    parser.add_argument("--strategy", choices=["A", "B", "C"])
    parser.add_argument(
        "--sources", action="store_true", help="列出送给模型的官方原文（包含未被引用的候选）"
    )
    parser.add_argument("--no-tools", action="store_true", help="禁用确定性名称映射")
    parser.add_argument("--trace", help="用新的编号目录保留运行记录，例如 110-demo")
    args = parser.parse_args()
    folder = new_run(args.trace) if args.trace else None
    app = Service()
    try:
        result = app.answer(args.question, args.model, args.strategy, not args.no_tools)
        print(result["visible"])
        if args.sources and result.get("items"):
            print("\n本次模型输入的候选原文，未必均支持回答")
            for i, x in enumerate(result["items"], 1):
                print(f"[{i}] {x['tag']} {x['heading']}\n{x['url']}\n{x['text']}")
        if folder:
            save(folder / "response.json", result)
    finally:
        app.engine.db.close()


if __name__ == "__main__":
    main()
