"""Render the measured POC as a shareable PDF and inspectable page previews."""
from __future__ import annotations

import argparse
import hashlib
import json
import textwrap
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.backends.backend_pdf import PdfPages  # noqa: E402
from matplotlib.patches import FancyBboxPatch  # noqa: E402

NAVY, PANEL, WHITE, MUTED, MINT, AMBER = "#101b2b", "#19283c", "#f1f5f9", "#abbdd0", "#6cdbc0", "#f4bb77"


def page(number, label):
    fig = plt.figure(figsize=(8.27, 11.69), facecolor=NAVY)
    fig.text(.08, .95, "granum AI", fontsize=20, color=WHITE, weight="bold")
    fig.text(.92, .951, label.upper(), ha="right", fontsize=8, color=MINT)
    fig.text(.08, .035, "Internal technical POC · 26 October 2026 · Source workspace", fontsize=8, color=MUTED)
    fig.text(.92, .035, str(number), ha="right", fontsize=8, color=MUTED)
    return fig


def paragraph(fig, x, y, text, *, width=85, size=10, color=MUTED):
    wrapped = "\n".join(textwrap.fill(line, width=width) for line in text.split("\n"))
    fig.text(x, y, wrapped, va="top", fontsize=size, color=color, linespacing=1.55)


def panel(fig, x, y, width, height):
    fig.patches.append(FancyBboxPatch((x, y), width, height, boxstyle="round,pad=0.012,rounding_size=0.01",
                                    transform=fig.transFigure, facecolor=PANEL, edgecolor=PANEL, zorder=-1))


def build(report, report_path, destination):
    if report.get("status") != "passed":
        raise ValueError("Only a completed passing report can produce this POC brief")
    destination.mkdir(parents=True, exist_ok=True)
    datasets = report["datasets"]
    analysis = report["discovery"]["result"]["summary"]
    pdf_path = destination / "Granum-technical-POC.pdf"
    with PdfPages(pdf_path, metadata={"Title": "Granum AI — measured technical proof of concept", "Author": "Granum AI"}) as pdf:
        fig = page(1, "Measured workflow")
        fig.text(.08, .86, "Difficult data.\nTraceable decisions.", fontsize=30, color=WHITE, weight="bold", linespacing=1.2)
        paragraph(fig, .08, .73, "A reproducible engineering demonstration on real COCO people photos and a crowded aerial sample. Every result below is tied to saved input versions and evidence.")
        for x, value, label in ((.09, sum(v["images"] for v in datasets.values()), "REAL IMAGES"),
                                (.38, sum(v["annotations"] for v in datasets.values()), "ANNOTATIONS"),
                                (.67, len(report["fault_cases"]), "FAULT EXERCISES")):
            panel(fig, x, .57, .24, .095)
            fig.text(x + .015, .615, f"{value:,}", fontsize=27, color=MINT, weight="bold")
            fig.text(x + .015, .585, label, fontsize=8, color=MUTED)
        fig.text(.08, .515, "Import → Inspect → Analyze → Version → Export", fontsize=15, color=WHITE, weight="bold")
        paragraph(fig, .08, .476, "Both datasets completed full first-frame image decoding, preflight, import, actual isolated-plugin analysis, immutable edit/reopen and COCO export/reimport. Source annotation files and row identity were preserved.")
        y = .355
        for name, data in datasets.items():
            title = "COCO people" if name.startswith("coco") else "Crowded aerial sample"
            fig.text(.08, y, title, fontsize=13, color=WHITE, weight="bold")
            paragraph(fig, .08, y - .025, f"{data['images']:,} images · {data['annotations']:,} annotations · {len(data['roundtrips'])} split round trips\nPreflight: {data['preflight_verdict']}. Maximum analyzed objects in one training image: {data['analysis']['maximum_objects_in_one_image']}.", size=10)
            y -= .115
        paragraph(fig, .08, .12, "Scope: local data and direct service handlers. Round-trip coordinates were checked within 1e-8. This is not a desktop/HTTP qualification, production scale guarantee or competitive benchmark.", size=9, color=AMBER)
        pdf.savefig(fig)
        fig.savefig(destination / "page-1.png", dpi=140, facecolor=fig.get_facecolor())
        plt.close(fig)

        fig = page(2, "Evidence-based intelligence")
        fig.text(.08, .86, f"{analysis['review_groups']} supported conditions.\n{analysis['selected_candidates'] - analysis['review_groups']} withheld.", fontsize=30, color=WHITE, weight="bold", linespacing=1.2)
        paragraph(fig, .08, .73, f"{analysis['conditions_searched']} feature conditions searched on {analysis['discovery_samples']} discovery samples. {analysis['selected_candidates']} candidates were frozen, then checked on {analysis['confirmation_samples']} separate confirmation samples. Conditions overlap; they are not independent discoveries.")
        axes = fig.add_axes([.43, .35, .48, .30], facecolor=NAVY)
        slices = analysis["slices"]
        for at, row in enumerate(slices):
            y = len(slices) - at - 1
            for offset, rate, low, high, color in ((.12, row["error_rate"], row["interval_low"], row["interval_high"], MINT if row["review_candidate"] else AMBER),
                                                   (-.12, row["comparison_error_rate"], row["comparison_interval_low"], row["comparison_interval_high"], MUTED)):
                if rate is not None:
                    axes.errorbar(rate * 100, y + offset, xerr=[[max(0, rate - low) * 100], [max(0, high - rate) * 100]],
                                  fmt="o", color=color, markersize=4, capsize=3, linewidth=1.5)
            label = row["group"].replace("smallest_relative_area", "minimum relative area").replace("object_count", "object count")
            if not row["review_candidate"]:
                label += " (withheld)"
            axes.text(-.04, y, textwrap.fill(label, 30), transform=axes.get_yaxis_transform(),
                      va="center", ha="right", color=WHITE, fontsize=8.5)
        axes.set_xlim(0, 104)
        axes.set_ylim(-.6, len(slices) - .4)
        axes.set_yticks([])
        axes.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
        axes.tick_params(colors=MUTED, labelsize=9)
        axes.spines[["top", "right", "left"]].set_visible(False)
        axes.spines["bottom"].set_color(MUTED)
        axes.grid(axis="x", color=MUTED, alpha=.15)
        fig.text(.43, .675, "● Condition", fontsize=10, color=MINT)
        fig.text(.65, .675, "● Complement", fontsize=10, color=MUTED)
        paragraph(fig, .08, .292, "An error means at least one false positive or false negative at recorded confidence 0.25. Numeric thresholds and feature combinations were fitted only on discovery data. Adjusted Wilson intervals and minimum support determine review flags.", size=10)
        paragraph(fig, .08, .18, "This is fresh analysis of previously recorded predictions from uniform seed 0, not a new inference or training run. Unique image hashes prevent repeated media across partitions. Hidden correlations and human usefulness remain unverified; confirmation must not be reused for tuning.", size=9, color=AMBER)
        pdf.savefig(fig)
        fig.savefig(destination / "page-2.png", dpi=140, facecolor=fig.get_facecolor())
        plt.close(fig)

        fig = page(3, "Readiness & next gate")
        fig.text(.08, .86, "Evidence before\na sales claim.", fontsize=30, color=WHITE, weight="bold", linespacing=1.2)
        prior = report["discovery"]["previous_training_experiment"]
        panel(fig, .09, .655, .81, .09)
        fig.text(.11, .70, f"{prior['mean_ap_delta'] * 100:+.2f} AP points", fontsize=25, color=AMBER, weight="bold")
        fig.text(.11, .675, "Earlier selection recipe versus uniform sampling · 3 paired training seeds", fontsize=9, color=MUTED)
        paragraph(fig, .08, .61, "The previous training experiment regressed on average. These diagnostics do not overturn that result. No claim of higher model accuracy, faster human review or superiority over a competitor is supported yet.")
        fig.text(.08, .50, "Route to a customer pilot", fontsize=16, color=WHITE, weight="bold")
        paragraph(fig, .08, .465, "1. Qualify actual Electron launch and HTTP access controls on permitted hosts.\n2. Verify fresh Linux/Windows installation, upgrade, recovery and uninstall.\n3. Define supported tasks, data limits and the pilot's acceptance measures.\n4. Run three scoped design-partner pilots with real reviewer feedback.", size=10)
        fig.text(.08, .295, "Track the remaining product work", fontsize=14, color=WHITE, weight="bold")
        paragraph(fig, .08, .265, "Enterprise SSO, remote scheduling, video, point clouds, retrieval workflows, broader GPU/task qualification and signed distribution remain open. Project access controls are an API boundary; trusted plugins retain host-account privileges.", size=10)
        paragraph(fig, .08, .15, "Suggested pilot measures: useful confirmed findings per 100 reviewed samples, time to a usable dataset version, failed operations/recovery effort and performance on a fresh held-out set. No clients have been contacted.", size=9, color=MINT)
        fingerprint = hashlib.sha256(report_path.read_bytes()).hexdigest()
        fig.text(.08, .075, "Evidence SHA-256: " + fingerprint, fontsize=5.8, color=MUTED, family="monospace")
        pdf.savefig(fig)
        fig.savefig(destination / "page-3.png", dpi=140, facecolor=fig.get_facecolor())
        plt.close(fig)
    return pdf_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(build(json.loads(args.report.read_text()), args.report, args.output))


if __name__ == "__main__":
    main()
