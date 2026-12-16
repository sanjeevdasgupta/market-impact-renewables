"""Compare the model versions v1 to v5 (see analysis_settings.py).

Shows how far the estimate moves at each step. Per zone, one row each
for wind and solar:

- left: one panel per step, the version before (grey) and after
  (colour), each with its 80% band;
- right: average effect per version (light = earlier, dark = later),
  with the change at each step and its paired 80% interval.

GB, which has v1 and v2, gets two figures,
outputs/GB/versions_{label}_part1.png (v1 to v3) and _part2.png (v3 to
v5, with v1 to v3 shown faintly for context), and a one-page summary,
_key_steps.png: step panels for the two steps that move the estimate
most (v1 to v2 and v3 to v4) next to the average effect of all five
versions. Other zones get one figure,
outputs/{zone}/versions_{label}.png.

Across zones, in outputs/comparison/{label}_versions/:

- version_steps.csv: average effect per version and change per step;
- dumbbell_{tech}.png: average effect in v3 vs v5 for every zone (GB's
  paper model, v1, as a grey diamond); solar also without Finland,
  whose very low penetration gives effects far outside the other
  zones' range.

Run from the repo root after dml_overall_wind, dml_overall_solar and
normalize_results for each version:

    uv run python -m double_machine_learning.plot_versions
    ZONE=GB uv run python -m double_machine_learning.plot_versions
        -> one zone only (the comparison files then cover that zone)
"""

import os

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from analysis_settings import MODELS, PLOT_SMOOTHING_SIGMA, get_analysis_settings, smooth
from zone_settings import ROOT, get_zone, list_zones

VERSIONS = list(MODELS)
STEPS = {
    "v1": "paper's model",
    "v2": "same controls\nin both models",
    "v3": "+ own\ntechnologies",
    "v4": "+ neighbours'\nresidual load",
    "v5": "+ holidays\nand ramps",
}
TITLES = {
    "v2": "same controls in both models",
    "v3": "+ own technologies",
    "v4": "+ neighbours' residual load",
    "v5": "+ holidays and ramps",
}
TECHS = ["wind", "solar"]
MEASURE = "cate_per_pct_load"  # EUR/MWh per 1% of average load
# Light to dark, one fixed shade per version (v1 lightest, v5
# darkest), used in the average-effect panels: blues for wind, yellow
# to dark orange for solar.
SHADES = {
    "wind": ["#7ab2ef", "#4f97e8", "#2a77d6", "#1a5aae", "#0d3a7a"],
    "solar": ["#d9ad00", "#d98000", "#c05e00", "#984200", "#622800"],
}
INK, INK2, AXIS, GRID = "#191919", "#666666", "#c2c2c2", "#ececec"
OLD = "#9a9a9a"  # step panels: the version before
NEW = {"wind": "#1a5aae", "solar": "#c05e00"}  # step panels: version after
CONTEXT = "#b5b5b5"  # versions shown only for context
# A zone gets one figure per part that has at least two of its versions.
PARTS = [["v1", "v2", "v3"], ["v3", "v4", "v5"]]
# GB summary figure: the two steps that move the estimate most.
KEY_STEPS = [("v1", "v2"), ("v3", "v4")]
# Solar dumbbell also without Finland, as described above.
DUMBBELLS = [("wind", []), ("solar", []), ("solar", ["FI"])]

plt.rcParams.update(
    {
        "font.size": 10,
        "axes.edgecolor": AXIS,
        "axes.labelcolor": INK2,
        "axes.titlecolor": INK,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "legend.frameon": False,
    }
)


def shown_name(v):
    """Return a version's name as shown in figures (v1 -> V1)."""
    return v.upper()


def settings(zone, model):
    """Return the analysis settings for one zone and version."""
    os.environ["MODEL"] = model  # get_analysis_settings reads MODEL
    return get_analysis_settings(zone)


def load(zone, tech):
    """Return the normalised results of every version that has run."""
    out = {}
    for v in VERSIONS:
        path = settings(zone, v)["output_dir"] / f"results_{tech}_normalized.csv"
        if path.exists():
            out[v] = pd.read_csv(path)
    return out


def window_summary(r, tech):
    """Return window means and 80% bands (10th/90th percentiles)."""
    g = r.groupby(f"mean_{tech}_penetration")[MEASURE]
    out = pd.DataFrame({"mean": g.mean(), "lower": g.quantile(0.1), "upper": g.quantile(0.9)})
    return out.rename_axis("penetration").reset_index()


def smoothed_summary(r, tech):
    """Return the window summary smoothed for display."""
    w = window_summary(r, tech)
    for col in ["mean", "lower", "upper"]:
        w[col] = smooth(w[col].to_numpy(), PLOT_SMOOTHING_SIGMA)
    return w


def draw_means(r, tech):
    """Return the average effect across windows for each draw.

    Rows are saved window by window, with the draws in order. With
    paired seeds, draw i resamples the same hours in every version, so
    draws can be differenced between versions.
    """
    pen = f"mean_{tech}_penetration"
    draw = r.groupby(pen, sort=False).cumcount()
    return r.assign(draw=draw).groupby("draw")[MEASURE].mean()


def paired(a, b, tech):
    """Return True when two versions have the same windows and draws."""
    pen = f"mean_{tech}_penetration"
    return len(a) == len(b) and np.allclose(a[pen].to_numpy(), b[pen].to_numpy())


def averages(data, tech, zone):
    """Return average effects, bands, step changes and a table record.

    The step changes come with their paired 80% interval.
    """
    versions = list(data)
    means = {v: draw_means(data[v], tech) for v in versions}
    record = {"zone": zone, "tech": tech}
    avg = {v: means[v].mean() for v in versions}
    band = {v: (means[v].quantile(0.1), means[v].quantile(0.9)) for v in versions}
    steps = {}
    for v in versions:
        record[f"avg_{v}"] = round(avg[v], 3)
    for a, b in zip(versions, versions[1:]):
        change = avg[b] - avg[a]
        record[f"step_{b}"] = round(change, 3)
        text = f"{change:+.2f}"
        if paired(data[a], data[b], tech):
            d = means[b] - means[a]
            dlo, dhi = d.quantile(0.1), d.quantile(0.9)
            record[f"step_{b}_lo"] = round(dlo, 3)
            record[f"step_{b}_hi"] = round(dhi, 3)
            text += f"\n[{dlo:+.2f}, {dhi:+.2f}]"
        else:
            text += "\n(not paired)"
        steps[b] = (change, text.replace("-", "−"))
    record["largest_step"] = max(steps, key=lambda v: abs(steps[v][0]))
    return avg, band, steps, record


def draw_averages(ax, tech, versions, active, avg, band, steps):
    """Draw the average effect per version on ax.

    Versions outside active are drawn faintly, for context.
    """
    # A fixed shade per version in every zone.
    shades = {v: SHADES[tech][VERSIONS.index(v)] for v in versions}
    x = np.arange(len(versions))
    for i in range(1, len(versions)):
        on = versions[i - 1] in active and versions[i] in active
        ax.plot(
            x[i - 1 : i + 1],
            [avg[versions[i - 1]], avg[versions[i]]],
            color=AXIS if on else CONTEXT,
            lw=1.8 if on else 1.4,
            ls="-" if on else (0, (2, 2)),
            zorder=1,
        )
    for i, v in enumerate(versions):
        on = v in active
        ax.vlines(i, *band[v], color=shades[v], lw=2.5, alpha=1 if on else 0.35, zorder=2)
        if on:
            ax.scatter(
                i, avg[v], s=60, color=shades[v], edgecolor="white", linewidth=1.2, zorder=3
            )
        else:
            ax.scatter(
                i,
                avg[v],
                s=46,
                facecolor="white",
                edgecolor=shades[v],
                linewidth=1.4,
                alpha=0.7,
                zorder=3,
            )
    y0 = min(b[0] for b in band.values())
    y1 = max(b[1] for b in band.values())
    span = (y1 - y0) or 1
    ax.set_ylim(y0 - 0.08 * span, y1 + 0.45 * span)
    # Step changes in a row above the dots, between the versions they
    # compare.
    for i in range(1, len(versions)):
        on = versions[i - 1] in active and versions[i] in active
        ax.text(
            i - 0.5,
            y1 + 0.25 * span,
            steps[versions[i]][1],
            ha="center",
            va="center",
            fontsize=7.5,
            color=INK if on else CONTEXT,
        )
    ax.text(-0.4, y1 + 0.41 * span, "change per step", fontsize=8, color=INK2, va="center")
    if y0 - 0.08 * span < 0 < y1 + 0.45 * span:
        ax.axhline(0, color=INK2, lw=0.8)
    ax.set_xticks(x, [f"{shown_name(v)}\n{STEPS[v]}" for v in versions], fontsize=8)
    for tick_label, v in zip(ax.get_xticklabels(), versions):
        if v not in active:
            tick_label.set_color(CONTEXT)
    ax.set_xlim(-0.5, len(versions) - 0.5)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.set_ylabel("Average effect across windows")
    ax.set_title(
        f"{tech.capitalize()}: average effect by version",
        loc="left",
        fontsize=11,
        fontweight="bold",
        pad=24,
    )


def figure(data, results, part, title, out, context_note, pairs=None):
    """Save one figure for the versions in part.

    Step panels for the versions in part; average effects for every
    version up to the part's last one. With pairs, step panels for
    those (before, after) pairs only, and every version is shown at
    full strength in the average effects.
    """
    if pairs is None:
        pairs = list(zip(part, part[1:]))
        last = VERSIONS.index(part[-1])
        shown = [v for v in VERSIONS if v in data["wind"] and VERSIONS.index(v) <= last]
        active = set(part)
    else:
        shown = [v for v in VERSIONS if v in data["wind"]]
        active = set(shown)
    in_panels = sorted({v for pair in pairs for v in pair}, key=VERSIONS.index)
    n, k = len(pairs), len(shown)
    fig, axes = plt.subplots(
        2,
        n + 1,
        figsize=(3.6 * n + 1.5 * k + 1.3, 10.8),
        gridspec_kw={"width_ratios": [1] * n + [0.42 * k + 0.15]},
    )
    for r, tech in enumerate(TECHS):
        w = {v: smoothed_summary(data[tech][v], tech) for v in in_panels}
        # The x range covers the bands, except the widest 2%.
        lo = min(min(np.quantile(w[v]["lower"], 0.02) for v in in_panels), 0)
        hi = max(max(np.quantile(w[v]["upper"], 0.98) for v in in_panels), 0)
        pad = 0.08 * (hi - lo)
        for c, (a, b) in enumerate(pairs):
            ax = axes[r, c]
            for v, colour, lw, alpha in [(a, OLD, 1.6, 0.22), (b, NEW[tech], 2.4, 0.25)]:
                ax.fill_betweenx(
                    w[v]["penetration"],
                    w[v]["lower"],
                    w[v]["upper"],
                    color=colour,
                    alpha=alpha,
                    lw=0,
                )
                ax.plot(
                    w[v]["mean"],
                    w[v]["penetration"],
                    color=colour,
                    lw=lw,
                    label=shown_name(v),
                )
            ax.axvline(0, color=INK2, lw=0.8)
            ax.grid(color=GRID, lw=0.8)
            ax.set_axisbelow(True)
            ax.set_xlim(lo - pad, hi + pad)
            if c:
                ax.sharey(axes[r, 0])
                ax.tick_params(labelleft=False)
            else:
                ax.set_ylabel(f"Forecasted {tech} penetration (%)")
                ax.set_xlabel("Effect on price (EUR/MWh per 1% of avg. load)")
            ax.set_title(
                f"{shown_name(a)} → {shown_name(b)}\n{TITLES[b]}",
                loc="left",
                fontsize=10,
                fontweight="bold",
                pad=22,
            )
            ax.legend(
                loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, handlelength=1.5, fontsize=8.5
            )
        avg, band, steps, _ = results[tech]
        draw_averages(axes[r, n], tech, shown, active, avg, band, steps)
        axes[r, 0].text(
            -0.3,
            1.17,
            tech.capitalize(),
            transform=axes[r, 0].transAxes,
            fontsize=13,
            fontweight="bold",
            color=INK,
        )
    fig.suptitle(title, x=0.012, ha="left", fontsize=15, fontweight="bold", color=INK)
    windows = "window" if PLOT_SMOOTHING_SIGMA == 1 else "windows"
    fig.text(
        0.012,
        0.005,
        "Curves and bands smoothed over neighbouring windows (Gaussian, "
        f"sigma = {PLOT_SMOOTHING_SIGMA} {windows}), display only; averages "
        "and step changes are not smoothed.\n"
        "Left: version before (grey) and after (colour), each with its "
        "10th to 90th percentile band across draws. Right: dots are "
        "averages across windows, bars the 10th to 90th percentile across "
        "draws;\nnumbers are the change at each step with its 10th to 90th "
        "percentile across paired draws. Draws resample hours "
        "independently, so all intervals are likely too narrow. Analysis "
        f"period and window: {label}.{context_note}",
        fontsize=8,
        color=INK2,
    )
    fig.tight_layout(rect=(0.01, 0.065, 1, 0.965))
    fig.savefig(out, dpi=300)
    plt.close(fig)
    print(f"saved {out}")


def dumbbell(table, tech, drop, out_dir):
    """Save the dumbbell of average effects in v3 and v5 across zones.

    v3 is the first version every zone has, v5 the final one.
    """
    t = table[(table["tech"] == tech) & ~table["zone"].isin(drop)]
    t = t.dropna(subset=["avg_v3", "avg_v5"])
    if t.empty:
        return
    fig, ax = plt.subplots(figsize=(8, 0.5 * len(t) + 1.6))
    ys = -np.arange(len(t), dtype=float)
    has_v1 = "avg_v1" in t and t["avg_v1"].notna().any()
    for y, (_, r) in zip(ys, t.iterrows()):
        ax.plot([r["avg_v3"], r["avg_v5"]], [y, y], color=AXIS, lw=2, zorder=1)
        if has_v1 and pd.notna(r["avg_v1"]):
            ax.scatter(
                r["avg_v1"],
                y,
                s=70,
                marker="D",
                facecolor="none",
                edgecolor=OLD,
                linewidth=1.4,
                zorder=2,
            )
        ax.scatter(
            r["avg_v5"], y, s=60, color=SHADES[tech][4], edgecolor="white", linewidth=1, zorder=3
        )
        # v3 as an open ring on top, so it stays visible when both
        # values are almost equal.
        ax.scatter(
            r["avg_v3"],
            y,
            s=85,
            facecolor="white",
            edgecolor=SHADES[tech][2],
            linewidth=2,
            zorder=4,
        )
    cols = ["avg_v3", "avg_v5"] + (["avg_v1"] if has_v1 else [])
    vals = t[cols].to_numpy(dtype=float)
    # The x range always includes zero.
    lo, hi = min(np.nanmin(vals), 0), max(np.nanmax(vals), 0)
    ax.set_xlim(lo - 0.06 * (hi - lo), hi + 0.06 * (hi - lo))
    ax.axvline(0, color=INK2, lw=0.8)
    ax.set_yticks(ys, [get_zone(z)["name"] for z in t["zone"]])
    ax.tick_params(axis="y", length=0)
    ax.set_ylim(ys[-1] - 0.7, 0.7)
    ax.grid(axis="x", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.set_xlabel("Average effect across windows " "(EUR/MWh per 1% of avg. load)")
    handles = [
        plt.Line2D(
            [],
            [],
            marker="o",
            ls="",
            markersize=8,
            markerfacecolor="white",
            markeredgecolor=SHADES[tech][2],
            markeredgewidth=2,
            label="V3 (first version in every zone)",
        ),
        plt.Line2D(
            [], [], marker="o", ls="", markersize=7, color=SHADES[tech][4], label="V5 (final)"
        ),
    ]
    if has_v1:
        handles.append(
            plt.Line2D(
                [],
                [],
                marker="D",
                ls="",
                markersize=6,
                markerfacecolor="none",
                markeredgecolor=OLD,
                markeredgewidth=1.4,
                label="V1, paper's model (GB only)",
            )
        )
    ax.legend(
        handles=handles,
        loc="lower left",
        bbox_to_anchor=(0, 1.0),
        ncol=3,
        fontsize=8.5,
        handletextpad=0.3,
    )
    ax.set_title(
        f"{tech.capitalize()}: average effect, V3 vs V5",
        loc="left",
        fontsize=12,
        fontweight="bold",
        pad=28,
    )
    note = ""
    if drop:
        names = ", ".join(get_zone(z)["name"] for z in drop)
        note = f" Not shown: {names}."
    # Footnote a fixed distance below the axis label, whatever the
    # number of zones.
    ax.annotate(
        "Average of the window estimates across the zone's "
        "penetration range (as in the version figures).\n"
        f"Analysis period and window: {label}.{note}",
        xy=(0, 0),
        xycoords="axes fraction",
        xytext=(0, -48),
        textcoords="offset points",
        fontsize=8,
        color=INK2,
        va="top",
    )
    suffix = "_without_" + "_".join(drop) if drop else ""
    name = f"dumbbell_{tech}{suffix}.png"
    fig.savefig(out_dir / name, dpi=300, bbox_inches="tight")
    plt.close(fig)
    print(f"saved {out_dir / name}")


zone_env = os.environ.get("ZONE")
zones = [zone_env] if zone_env else list_zones()
# For example 2020-2025_w5000.
label = settings(zones[0], "v5")["output_dir"].name.removesuffix("_v5")

rows = []
for zone in zones:
    data = {tech: load(zone, tech) for tech in TECHS}
    if any(len(data[t]) < 2 for t in TECHS) or list(data["wind"]) != list(data["solar"]):
        print(f"{zone}: needs the same two or more versions for wind and " "solar, skipped")
        continue
    results = {tech: averages(data[tech], tech, zone) for tech in TECHS}
    rows += [results[tech][3] for tech in TECHS]
    parts = [[v for v in p if v in data["wind"]] for p in PARTS]
    parts = [p for p in parts if len(p) >= 2]
    name = get_zone(zone)["name"]
    for i, part in enumerate(parts, 1):
        if len(parts) == 1:
            title, suffix = f"{name}: estimates by model version", ""
        else:
            span = f"{shown_name(part[0])} to {shown_name(part[-1])}"
            title = f"{name} ({i} of {len(parts)}): {span}"
            suffix = f"_part{i}"
        earlier = [v for v in data["wind"] if VERSIONS.index(v) < VERSIONS.index(part[0])]
        note = ""
        if earlier:
            note = (
                f" Faint dotted part: {shown_name(earlier[0])} to "
                f"{shown_name(part[0])}, for context (see part 1)."
            )
        out = ROOT / "outputs" / zone / f"versions_{label}{suffix}.png"
        figure(data, results, part, title, out, note)
    if all(v in data["wind"] for pair in KEY_STEPS for v in pair):
        out = ROOT / "outputs" / zone / f"versions_{label}_key_steps.png"
        note = (
            "\nSteps V2 to V3 and V4 to V5 change the average by little and are "
            "shown in the step chart only (curves in the two-part figures)."
        )
        title = f"{name}: the two steps that move the estimate most"
        figure(data, results, None, title, out, note, pairs=KEY_STEPS)

# Table across zones: average effect per version and change per step.
if rows:
    out_dir = ROOT / "outputs" / "comparison" / f"{label}_versions"
    out_dir.mkdir(parents=True, exist_ok=True)
    table = pd.DataFrame(rows)
    order = (
        ["zone", "tech"]
        + [f"avg_{v}" for v in VERSIONS]
        + [f"step_{v}{s}" for v in VERSIONS[1:] for s in ("", "_lo", "_hi")]
        + ["largest_step"]
    )
    table = table[[c for c in order if c in table.columns]]
    table.to_csv(out_dir / "version_steps.csv", index=False)
    print(table.to_string(index=False))
    for tech, drop in DUMBBELLS:
        dumbbell(table, tech, drop, out_dir)
