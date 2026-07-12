#!/usr/bin/env python3
"""
MCP 测试框架 - 主入口 (简洁版)

遵循 Linus 的"好品味"原则：
- CLI入口只负责参数解析和委托
- 每个命令<20行
- 无业务逻辑，无深度嵌套

作者: AI Assistant (Linus重构版)
日期: 2025-08-18
版本: 2.0.0 (简洁版)
"""

import sys
import json as json_module
from pathlib import Path
import typer
from rich import print as rprint

# 添加项目根目录到路径
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

# 加载环境变量 - 确保数据库配置可用
try:
    from dotenv import load_dotenv

    env_file = project_root / ".env"
    if env_file.exists():
        load_dotenv(env_file)
        # rprint(f"[dim]✅ 已加载环境变量: {env_file}[/dim]")
except ImportError:
    pass  # python-dotenv 不是必须依赖

from src.core.cli_handlers import get_cli_handler
from src.core.skill_runner import (
    StaticOutputProvider,
    run_skill_evals,
)
from src.core.skill_trigger import (
    load_catalog_entry,
    load_distractor_entries,
    load_trigger_queries,
    run_trigger_evals,
)
from src.core.skill_validator import validate_skill_collection, validate_skill_dir
from src.core.tester import TestConfig

app = typer.Typer(
    name="batch-mcp",
    help="动态 MCP 工具部署和测试框架 - 简洁版",
    add_completion=False,
    rich_markup_mode="rich",
)

handler = get_cli_handler()


@app.command("test-url")
def test_single_url(
    url: str = typer.Argument(..., help="要测试的 MCP 工具 URL"),
    timeout: int = typer.Option(600, "--timeout", "-t", help="测试超时时间（秒）"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="详细输出模式"),
    save_report: bool = typer.Option(
        True, "--save-report/--no-save-report", help="保存测试报告"
    ),
    cleanup: bool = typer.Option(True, "--cleanup/--no-cleanup", help="自动清理"),
    smart: bool = typer.Option(
        True, "--smart/--no-smart", help="启用AI智能测试（默认开启）"
    ),
    db_export: bool = typer.Option(
        True, "--db-export/--no-db-export", help="导出结果到数据库（默认开启）"
    ),
    evaluate: bool = typer.Option(
        True, "--evaluate/--no-evaluate", help="对工具进行评估（默认开启）"
    ),
):
    """测试单个 MCP 工具 URL"""
    rprint(f"[bold green]🎯 开始测试 MCP 工具:[/bold green] {url}")

    config = TestConfig(
        timeout, verbose, smart, cleanup, save_report, db_export, evaluate
    )
    success = handler.test_url(url, config)

    if success:
        rprint(f"\n[bold green]🎉 {url} 测试完成！[/bold green]")
    else:
        raise typer.Exit(1)


@app.command("test-package")
def test_package(
    package: str = typer.Argument(..., help="要测试的 MCP 包名"),
    timeout: int = typer.Option(600, "--timeout", "-t", help="测试超时时间（秒）"),
    verbose: bool = typer.Option(False, "--verbose", "-v", help="详细输出模式"),
    save_report: bool = typer.Option(
        True, "--save-report/--no-save-report", help="保存测试报告"
    ),
    cleanup: bool = typer.Option(True, "--cleanup/--no-cleanup", help="自动清理"),
    smart: bool = typer.Option(
        True, "--smart/--no-smart", help="启用AI智能测试（默认开启）"
    ),
    db_export: bool = typer.Option(
        True, "--db-export/--no-db-export", help="导出结果到数据库（默认开启）"
    ),
    evaluate: bool = typer.Option(
        True, "--evaluate/--no-evaluate", help="对工具进行评估（默认开启）"
    ),
):
    """直接测试指定的 MCP 包"""
    rprint(f"[bold green]📦 开始测试 MCP 包:[/bold green] {package}")

    config = TestConfig(
        timeout, verbose, smart, cleanup, save_report, db_export, evaluate
    )
    success = handler.test_package(package, config)

    if success:
        rprint(f"\n[bold green]🎉 {package} 测试完成！[/bold green]")
    else:
        raise typer.Exit(1)


@app.command("list-tools")
def list_available_tools(
    category: str = typer.Option(None, "--category", "-c", help="按类别筛选"),
    search: str = typer.Option(None, "--search", "-s", help="搜索工具"),
    limit: int = typer.Option(20, "--limit", "-l", help="显示数量限制"),
    show_package: bool = typer.Option(False, "--show-package", help="显示包名"),
):
    """列出可用的 MCP 工具"""
    rprint("[bold green]📋 加载 MCP 工具列表...[/bold green]")
    handler.list_tools(category, search, limit, show_package)


@app.command("eval-skill")
def eval_skill(
    skill_path: Path = typer.Argument(..., help="要评估的 Agent Skill 目录"),
    strict: bool = typer.Option(True, "--strict/--no-strict", help="启用严格规范校验"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON 结果"),
    run_evals: bool = typer.Option(
        False, "--run-evals", help="运行 evals/evals.json 行为评估"
    ),
    target_output: str = typer.Option(
        None, "--target-output", help="deterministic run 的 with-skill 输出"
    ),
    baseline_output: str = typer.Option(
        None, "--baseline-output", help="deterministic run 的 without-skill 输出"
    ),
    target_outputs_dir: Path = typer.Option(
        None,
        "--target-outputs-dir",
        help="with-skill 轮的输出文件目录（file_assertions 评估对象）",
    ),
    baseline_outputs_dir: Path = typer.Option(
        None,
        "--baseline-outputs-dir",
        help="without-skill 轮的输出文件目录",
    ),
    iterations: int = typer.Option(
        1, "--iterations", help="每个用例每种模式的运行次数（>1 时输出 mean/stddev）"
    ),
    check_triggers: bool = typer.Option(
        False, "--check-triggers", help="运行 description 触发准确性评估"
    ),
    trigger_queries: Path = typer.Option(
        None,
        "--trigger-queries",
        help="触发评估 query 集 JSON（默认 <skill>/evals/trigger_queries.json）",
    ),
    trigger_runs: int = typer.Option(
        3, "--trigger-runs", help="每条 trigger query 的运行次数"
    ),
    trigger_threshold: float = typer.Option(
        0.5, "--trigger-threshold", help="trigger_rate 通过阈值"
    ),
    distractors_root: Path = typer.Option(
        None,
        "--distractors-root",
        help="扫描该目录下的其他 skill 作为 catalog 干扰项",
    ),
    output: Path = typer.Option(
        None, "--output", "-o", help="保存 JSON 评估报告的文件路径"
    ),
):
    """静态评估 Agent Skill 目录"""
    result = validate_skill_dir(skill_path, strict=strict)
    payload = {"target_type": "skill", **result.to_dict()}

    eval_run = None
    trigger_run = None
    if (run_evals or check_triggers) and result.valid:
        target_provider = _build_skill_eval_provider(
            target_output=target_output,
            baseline_output=baseline_output,
            target_outputs_dir=target_outputs_dir,
            baseline_outputs_dir=baseline_outputs_dir,
        )

        if run_evals:
            eval_run = run_skill_evals(
                skill_path,
                target_provider=target_provider,
                baseline=True,
                iterations=iterations,
            )
            payload["eval_run"] = eval_run.to_dict()

        if check_triggers:
            trigger_run = _run_trigger_check(
                skill_path=skill_path,
                target_provider=target_provider,
                trigger_queries=trigger_queries,
                trigger_runs=trigger_runs,
                trigger_threshold=trigger_threshold,
                distractors_root=distractors_root,
            )
            payload["trigger_run"] = trigger_run.to_dict()

        payload["report"] = _build_skill_report(result, eval_run, trigger_run)

    if output:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json_module.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if json_output:
        typer.echo(json_module.dumps(payload, ensure_ascii=False, indent=2))
    else:
        status = "✅ 通过" if result.valid else "❌ 未通过"
        rprint(f"[bold green]Skill 静态评估:[/bold green] {skill_path}")
        rprint(f"[bold]{status}[/bold]")
        for error in result.errors:
            rprint(f"[red]- {error}[/red]")
        for warning in result.warnings:
            rprint(f"[yellow]- {warning}[/yellow]")
        if eval_run or trigger_run:
            _print_skill_report(payload["report"])
        if output:
            rprint(f"[blue]报告已保存: {output}[/blue]")

    if not result.valid:
        raise typer.Exit(1)

    if eval_run and eval_run.summary["with_skill"]["pass_rate"] < 1.0:
        raise typer.Exit(1)

    if trigger_run and trigger_run.summary["accuracy"] < 1.0:
        raise typer.Exit(1)


def _run_trigger_check(
    skill_path: Path,
    target_provider,
    trigger_queries: Path | None,
    trigger_runs: int,
    trigger_threshold: float,
    distractors_root: Path | None,
):
    queries_path = trigger_queries or (skill_path / "evals" / "trigger_queries.json")
    if not queries_path.exists():
        rprint(f"[red]❌ 触发评估 query 集不存在: {queries_path}[/red]")
        raise typer.Exit(1)

    queries = load_trigger_queries(queries_path)
    distractors = []
    if distractors_root:
        target_name = load_catalog_entry(skill_path).name
        distractors = load_distractor_entries(distractors_root, target_name)

    return run_trigger_evals(
        skill_path,
        provider=target_provider,
        queries=queries,
        distractors=distractors,
        runs_per_query=trigger_runs,
        threshold=trigger_threshold,
    )


def _build_skill_report(validation_result, eval_run, trigger_run=None) -> dict:
    report = {"skill_valid": validation_result.valid}

    if eval_run:
        summary = eval_run.summary
        report["total_cases"] = eval_run.total_cases
        report["with_skill_pass_rate"] = summary["with_skill"]["pass_rate"]
        if "without_skill" in summary:
            report["without_skill_pass_rate"] = summary["without_skill"]["pass_rate"]
        if "skill_uplift" in summary:
            uplift = summary["skill_uplift"]
            report["pass_rate_delta"] = uplift["pass_rate_delta"]
            report["skill_improved_over_baseline"] = uplift["improved"]
        report["iterations"] = summary["iterations"]
        report["benchmark"] = summary["benchmark"]
        report["provider_usage"] = summary["provider_usage"]
        report["assertion_audit"] = summary["assertion_audit"]
        report["failed_runs"] = [
            {
                "case_id": run.case_id,
                "mode": run.mode,
                "iteration": run.iteration,
                "failed_assertions": [
                    {"type": a.type, "value": a.value, "evidence": a.evidence}
                    for a in run.assertions
                    if not a.passed
                ],
            }
            for run in eval_run.runs
            if not run.passed
        ]

    if trigger_run:
        report["trigger"] = {
            "skill_name": trigger_run.skill_name,
            "total_queries": trigger_run.total_queries,
            "runs_per_query": trigger_run.runs_per_query,
            "threshold": trigger_run.threshold,
            **trigger_run.summary,
            "failed_queries": [
                {
                    "query": result.query,
                    "should_trigger": result.should_trigger,
                    "trigger_rate": result.trigger_rate,
                }
                for result in trigger_run.results
                if not result.passed
            ],
        }

    return report


def _print_skill_report(report: dict) -> None:
    if "total_cases" in report:
        rprint("[bold green]行为评估报告:[/bold green]")
        rprint(f"[blue]用例数: {report['total_cases']}[/blue]")
        rprint(
            f"[blue]with_skill pass_rate: {report['with_skill_pass_rate']:.2f}[/blue]"
        )
        if "without_skill_pass_rate" in report:
            rprint(
                f"[blue]without_skill pass_rate: {report['without_skill_pass_rate']:.2f}[/blue]"
            )
        if "pass_rate_delta" in report:
            color = "green" if report["skill_improved_over_baseline"] else "yellow"
            rprint(f"[{color}]skill uplift: {report['pass_rate_delta']:+.2f}[/{color}]")
        if report.get("iterations", 1) > 1:
            stats = report["benchmark"]["run_summary"]["with_skill"]["pass_rate"]
            rprint(
                f"[dim]iterations: {report['iterations']} | "
                f"with_skill pass_rate mean±stddev: "
                f"{stats['mean']:.2f}±{stats['stddev']:.2f}[/dim]"
            )
        usage = report["provider_usage"]
        rprint(
            f"[dim]provider: {', '.join(usage['providers'])} | "
            f"model: {', '.join(usage['models'])} | "
            f"calls: {usage['calls']} | "
            f"tokens in/out: {usage['total_input_tokens']}/{usage['total_output_tokens']} | "
            f"latency: {usage['total_latency_ms']}ms[/dim]"
        )
        for failed in report["failed_runs"]:
            rprint(f"[red]✗ {failed['case_id']} ({failed['mode']})[/red]")
            for assertion in failed["failed_assertions"]:
                rprint(f"[red]  - {assertion['evidence']}[/red]")
        audit = report.get("assertion_audit", {})
        if audit.get("checked"):
            for entry in audit["non_discriminating"]:
                rprint(
                    f"[yellow]⚠ 无区分度断言（两轮都通过，测不出 skill 价值）: "
                    f"{entry['case_id']} :: {entry['assertion'][:60]}[/yellow]"
                )
            for entry in audit["always_failing"]:
                rprint(
                    f"[yellow]⚠ 恒失败断言（两轮都失败，可能写错或过难）: "
                    f"{entry['case_id']} :: {entry['assertion'][:60]}[/yellow]"
                )

    if "trigger" in report:
        trigger = report["trigger"]
        rprint("[bold green]触发准确性报告:[/bold green]")
        rprint(
            f"[blue]queries: {trigger['total_queries']} | "
            f"runs/query: {trigger['runs_per_query']} | "
            f"threshold: {trigger['threshold']}[/blue]"
        )
        rprint(f"[blue]accuracy: {trigger['accuracy']:.2f}[/blue]")
        if "should_trigger_pass_rate" in trigger:
            rprint(
                f"[dim]should-trigger pass: {trigger['should_trigger_pass_rate']:.2f}[/dim]"
            )
        if "should_not_trigger_pass_rate" in trigger:
            rprint(
                f"[dim]should-not-trigger pass: {trigger['should_not_trigger_pass_rate']:.2f}[/dim]"
            )
        for failed in trigger["failed_queries"]:
            expected = "应触发" if failed["should_trigger"] else "不应触发"
            rprint(
                f"[red]✗ {expected} rate={failed['trigger_rate']:.2f}: "
                f"{failed['query'][:70]}[/red]"
            )


def _build_skill_eval_provider(
    target_output: str | None,
    baseline_output: str | None,
    target_outputs_dir: Path | None = None,
    baseline_outputs_dir: Path | None = None,
):
    """CLI runs are deterministic; LLM-driven runs happen in the host agent.

    The programmatic API (run_skill_evals) accepts any provider/judge object,
    which is how the skill-mode host agent supplies model outputs.
    """

    from src.core.skill_file_asserts import read_outputs_dir

    if target_output is None:
        rprint("[red]❌ 请提供 --target-output（with-skill 轮的输出文本）[/red]")
        raise typer.Exit(1)
    return StaticOutputProvider(
        with_skill_output=target_output,
        without_skill_output=baseline_output,
        with_skill_files=(
            read_outputs_dir(target_outputs_dir) if target_outputs_dir else None
        ),
        without_skill_files=(
            read_outputs_dir(baseline_outputs_dir) if baseline_outputs_dir else None
        ),
    )


@app.command("list-skills")
def list_skills(
    root_path: Path = typer.Argument(..., help="要扫描的 Agent Skill 仓库或目录"),
    health: bool = typer.Option(False, "--health", help="输出健康检查汇总"),
    strict: bool = typer.Option(True, "--strict/--no-strict", help="启用严格规范校验"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON 结果"),
):
    """发现并静态评估 Agent Skill 集合"""
    result = validate_skill_collection(root_path, strict=strict)
    payload = {"target_type": "skill_collection", **result.to_dict()}

    if json_output:
        typer.echo(json_module.dumps(payload, ensure_ascii=False, indent=2))
    else:
        rprint(f"[bold green]Skill 集合:[/bold green] {root_path}")
        rprint(f"[blue]发现 {result.total_skills} 个 skill[/blue]")
        if health:
            rprint(
                f"[blue]健康检查: {result.valid_count} 通过, {result.invalid_count} 未通过[/blue]"
            )
        for skill in result.skills:
            status = "✅" if skill.valid else "❌"
            rprint(f"{status} {skill.path}")
            for error in skill.errors:
                rprint(f"[red]  - {error}[/red]")
        for error in result.errors:
            rprint(f"[red]- {error}[/red]")

    if health and not result.valid:
        raise typer.Exit(1)


@app.command("init-env")
def init_environment():
    """初始化测试环境"""
    rprint("[bold green]🔧 初始化测试环境...[/bold green]")
    # 简化的环境检查
    try:
        from src.utils.csv_parser import get_mcp_parser
        from src.core.simple_mcp_deployer import get_simple_mcp_deployer

        parser = get_mcp_parser()
        tools = parser.get_all_tools()
        rprint(f"[green]✅ 找到 {len(tools)} 个可用工具[/green]")

        deployer = get_simple_mcp_deployer()
        rprint("[green]✅ 部署器已就绪[/green]")
        rprint("[green]✅ 环境检查完成[/green]")

    except Exception as e:
        rprint(f"[red]❌ 环境检查失败: {e}[/red]")
        raise typer.Exit(1)


@app.callback()
def main(version: bool = typer.Option(False, "--version", help="显示版本信息")):
    """MCP 测试框架 - 简洁版"""
    if version:
        rprint("[bold green]Batch MCP Testing Framework v2.0.0 (简洁版)[/bold green]")
        raise typer.Exit()


if __name__ == "__main__":
    app()
