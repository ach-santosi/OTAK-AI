#!/usr/bin/env python3
"""Deterministic L3 Specialist Verifier: Unit Economics & Sensitivity Calculator.

Eliminates mental-math hallucinations in strategy-business analyses by computing
Conservative / Base / Optimistic scenarios, break-even volume, LTV:CAC, payback months,
automatic kill-criteria warnings, and a churn x CAC sensitivity grid.
Pure Python standard library.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any


def _compute_single_scenario(
    name: str,
    price: float,
    cogs: float,
    payment_fee_pct: float,
    cac: float,
    monthly_churn_pct: float,
    fixed_monthly_cost: float,
) -> dict[str, Any]:
    for fname, val in (
        ("price", price),
        ("cogs", cogs),
        ("payment_fee_pct", payment_fee_pct),
        ("cac", cac),
        ("monthly_churn_pct", monthly_churn_pct),
        ("fixed_monthly_cost", fixed_monthly_cost),
    ):
        if not math.isfinite(val):
            raise ValueError(f"{fname} must be a finite number")
    if price <= 0:
        raise ValueError("price must be > 0")
    if cogs < 0 or cac < 0 or fixed_monthly_cost < 0:
        raise ValueError("cogs, cac, and fixed_monthly_cost must be >= 0")
    if not (0.0 <= payment_fee_pct < 100.0):
        raise ValueError("payment_fee_pct must be in [0, 100)")
    if not (0.0 < monthly_churn_pct <= 100.0):
        raise ValueError("monthly_churn_pct must be in (0, 100]")

    fee = price * (payment_fee_pct / 100.0)
    net_revenue = price - fee
    contribution_margin = net_revenue - cogs
    gross_margin_pct = (contribution_margin / price) * 100.0 if price > 0 else 0.0

    avg_lifetime_months = 100.0 / monthly_churn_pct
    ltv = contribution_margin * avg_lifetime_months
    ltv_cac = (ltv / cac) if cac > 0 else (math.inf if ltv > 0 else 0.0)
    payback_months = (cac / contribution_margin) if contribution_margin > 0 else math.inf
    break_even_customers = (
        math.ceil(fixed_monthly_cost / contribution_margin)
        if contribution_margin > 0
        else None
    )

    warnings: list[str] = []
    if contribution_margin <= 0:
        warnings.append("KILL_CRITERIA: Contribution margin <= 0 (rugi pada setiap unit terjual).")
    if cac > 0 and ltv_cac < 3.0:
        warnings.append(f"WARNING: LTV:CAC = {ltv_cac:.2f}x (< 3.0x ambang sehat SaaS/subscription).")
    if math.isfinite(payback_months) and payback_months > 12.0:
        warnings.append(f"WARNING: CAC payback = {payback_months:.1f} bulan (> 12 bulan).")
    elif not math.isfinite(payback_months):
        warnings.append("KILL_CRITERIA: CAC tidak pernah balik modal (margin non-positif).")
    if monthly_churn_pct >= 10.0:
        warnings.append(f"WARNING: Monthly churn tinggi ({monthly_churn_pct:.1f}%/bln; rata-rata umur {avg_lifetime_months:.1f} bln).")

    return {
        "scenario": name,
        "inputs": {
            "price": round(price, 4),
            "cogs": round(cogs, 4),
            "payment_fee_pct": round(payment_fee_pct, 4),
            "cac": round(cac, 4),
            "monthly_churn_pct": round(monthly_churn_pct, 4),
            "fixed_monthly_cost": round(fixed_monthly_cost, 4),
        },
        "metrics": {
            "payment_fee": round(fee, 2),
            "net_revenue_per_unit": round(net_revenue, 2),
            "contribution_margin": round(contribution_margin, 2),
            "gross_margin_pct": round(gross_margin_pct, 2),
            "avg_lifetime_months": round(avg_lifetime_months, 2),
            "ltv": round(ltv, 2),
            "ltv_cac_ratio": round(ltv_cac, 2) if math.isfinite(ltv_cac) else "INF",
            "cac_payback_months": round(payback_months, 2) if math.isfinite(payback_months) else "NEVER",
            "break_even_active_customers": break_even_customers,
        },
        "viable": contribution_margin > 0 and (cac == 0 or ltv_cac >= 3.0) and (
            math.isfinite(payback_months) and payback_months <= 12.0
        ),
        "warnings": warnings,
    }


def evaluate_unit_economics(params: dict[str, Any]) -> dict[str, Any]:
    price = float(params["price"])
    cogs = float(params.get("cogs", 0.0))
    fee_pct = float(params.get("payment_fee_pct", 3.0))
    cac = float(params.get("cac", 0.0))
    churn_pct = float(params.get("monthly_churn_pct", 5.0))
    fixed_cost = float(params.get("fixed_monthly_cost", 0.0))

    conservative = _compute_single_scenario(
        "conservative",
        price=price * 0.9,
        cogs=cogs * 1.15,
        payment_fee_pct=fee_pct,
        cac=cac * 1.25,
        monthly_churn_pct=min(100.0, churn_pct * 1.35),
        fixed_monthly_cost=fixed_cost * 1.15,
    )
    base = _compute_single_scenario(
        "base",
        price=price,
        cogs=cogs,
        payment_fee_pct=fee_pct,
        cac=cac,
        monthly_churn_pct=churn_pct,
        fixed_monthly_cost=fixed_cost,
    )
    optimistic = _compute_single_scenario(
        "optimistic",
        price=price * 1.1,
        cogs=cogs * 0.9,
        payment_fee_pct=fee_pct,
        cac=cac * 0.8,
        monthly_churn_pct=max(1e-4, churn_pct * 0.75),
        fixed_monthly_cost=fixed_cost,
    )

    sensitivity: list[dict[str, Any]] = []
    for churn_mult in (0.75, 1.0, 1.25):
        for cac_mult in (0.75, 1.0, 1.25):
            sc_churn = min(100.0, max(1e-4, churn_pct * churn_mult))
            sc = _compute_single_scenario(
                f"churn_x{churn_mult}_cac_x{cac_mult}",
                price=price,
                cogs=cogs,
                payment_fee_pct=fee_pct,
                cac=cac * cac_mult,
                monthly_churn_pct=sc_churn,
                fixed_monthly_cost=fixed_cost,
            )
            sensitivity.append(
                {
                    "churn_pct": round(sc_churn, 4),
                    "cac": round(cac * cac_mult, 2),
                    "ltv_cac_ratio": sc["metrics"]["ltv_cac_ratio"],
                    "cac_payback_months": sc["metrics"]["cac_payback_months"],
                    "viable": sc["viable"],
                }
            )

    if conservative["viable"]:
        verdict = "PASS_CONSERVATIVE"
    elif base["viable"]:
        verdict = "CONDITIONAL_BASE_ONLY"
    else:
        verdict = "FAIL_UNIT_ECONOMICS"

    return {
        "verifier": "unit_economics_calc",
        "verdict": verdict,
        "scenarios": {
            "conservative": conservative,
            "base": base,
            "optimistic": optimistic,
        },
        "sensitivity_grid": sensitivity,
    }


def _format_human(report: dict[str, Any]) -> str:
    lines = [f"VERIFIER: unit_economics_calc | Verdict: {report['verdict']}", ""]
    lines.append("| Metrik | Konservatif | Dasar | Optimistis |")
    lines.append("| :--- | ---: | ---: | ---: |")
    sc = report["scenarios"]
    metric_keys = (
        ("Contribution Margin", "contribution_margin"),
        ("Gross Margin (%)", "gross_margin_pct"),
        ("Avg Lifetime (bln)", "avg_lifetime_months"),
        ("LTV", "ltv"),
        ("LTV:CAC", "ltv_cac_ratio"),
        ("CAC Payback (bln)", "cac_payback_months"),
        ("Break-Even Customers", "break_even_active_customers"),
    )
    for label, key in metric_keys:
        c_val = sc["conservative"]["metrics"][key]
        b_val = sc["base"]["metrics"][key]
        o_val = sc["optimistic"]["metrics"][key]
        lines.append(f"| {label} | {c_val} | {b_val} | {o_val} |")

    all_warnings = []
    for name in ("conservative", "base"):
        for w in sc[name]["warnings"]:
            all_warnings.append(f"- [{name}] {w}")
    if all_warnings:
        lines.append("\n[RISIKO & KILL CRITERIA]")
        lines.extend(all_warnings)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic L3 Unit Economics & Sensitivity Verifier")
    parser.add_argument("--input-json", type=Path, default=None, help="Path to JSON file with numeric parameters")
    parser.add_argument("--price", type=float, default=None)
    parser.add_argument("--cogs", type=float, default=0.0)
    parser.add_argument("--payment-fee-pct", type=float, default=3.0)
    parser.add_argument("--cac", type=float, default=0.0)
    parser.add_argument("--monthly-churn-pct", type=float, default=5.0)
    parser.add_argument("--fixed-monthly-cost", type=float, default=0.0)
    parser.add_argument("--json", dest="as_json", action="store_true", help="Output structured JSON")
    args = parser.parse_args(argv)

    if args.input_json is not None:
        params = json.loads(args.input_json.read_text(encoding="utf-8"))
    elif args.price is not None:
        params = {
            "price": args.price,
            "cogs": args.cogs,
            "payment_fee_pct": args.payment_fee_pct,
            "cac": args.cac,
            "monthly_churn_pct": args.monthly_churn_pct,
            "fixed_monthly_cost": args.fixed_monthly_cost,
        }
    else:
        print("ERROR: Provide --input-json or --price.", file=sys.stderr)
        return 2

    try:
        report = evaluate_unit_economics(params)
    except (KeyError, ValueError, TypeError) as exc:
        print(f"ERROR: Invalid unit economics input: {exc}", file=sys.stderr)
        return 2

    if args.as_json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_human(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
