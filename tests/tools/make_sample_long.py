"""Throwaway generator script for tests/sample_long.pdf.

Uses reportlab inside a disposable container so reportlab stays out of
requirements.txt and out of the runtime Docker image.
"""

import sys
from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

PAGES = [
    (
        "Page 1: Geothermal Energy in Iceland",
        [
            "The Hellisheidi Geothermal Plant began operating in 2006 near Reykjavik, "
            "delivering an electrical capacity of 303 megawatts alongside district hot water.",
            "In 2014, chief engineer Katrina Jonsdottir led the Carbfix mineral "
            "carbonation pilot, pumping dissolved carbon dioxide into porous basaltic "
            "rock 500 meters underground where it turns into solid carbonate.",
        ],
    ),
    (
        "Page 2: Ancient Polynesian Wayfinding",
        [
            "In 1976, Micronesian master navigator Mau Piailug guided the double-hulled "
            "voyaging canoe Hokulea from Hawaii to Tahiti using only stars, swells, and "
            "seabird flight paths without modern instruments.",
            "Traditional Pacific star compasses divide the horizon into 32 directional "
            "houses, allowing crews to hold steady bearings across 2,400 nautical miles "
            "of open ocean.",
        ],
    ),
    (
        "Page 3: High-Speed Rail in Japan",
        [
            "The Tokaido Shinkansen opened on October 1, 1964, linking Tokyo and "
            "Shin-Osaka at an initial cruising speed of 210 kilometers per hour.",
            "Chief engineer Hideo Shima oversaw the Series 0 electric trainset, pairing "
            "aerodynamic nose cones with automated cab signaling across 515 kilometers "
            "of grade-separated track.",
        ],
    ),
    (
        "Page 4: Deep-Ocean Hydrothermal Vents",
        [
            "In 1977, the deep-sea submersible Alvin discovered black smoker "
            "hydrothermal vents along the Galapagos Rift at a depth of 2,500 meters.",
            "Marine biologist Colleen Cavanaugh demonstrated in 1981 that giant "
            "tubeworms survive through symbiotic sulfur-oxidizing bacteria rather than "
            "sunlight, thriving beside mineral plumes heated to 380 degrees Celsius.",
        ],
    ),
    (
        "Page 5: Renaissance Printing in Venice",
        [
            "Humanist printer Aldus Manutius established the Aldine Press in Venice "
            "in 1494 and commissioned punchcutter Francesco Griffo to create the first "
            "slanted italic typeface in 1501.",
            "Aldine pocket octavo editions cut book costs by 75 percent compared with "
            "heavy folio volumes and typically ran 1,000 copies per printing.",
        ],
    ),
]


def _wrap_text(text: str, max_chars: int = 78) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current: list[str] = []
    for word in words:
        if sum(len(w) for w in current) + len(current) + len(word) > max_chars:
            lines.append(" ".join(current))
            current = [word]
        else:
            current.append(word)
    if current:
        lines.append(" ".join(current))
    return lines


def build_pdf(output_path: Path) -> None:
    c = canvas.Canvas(str(output_path), pagesize=letter)
    for title, paragraphs in PAGES:
        y = 740
        c.setFont("Helvetica-Bold", 14)
        c.drawString(60, y, title)
        y -= 30

        c.setFont("Helvetica", 11)
        for para in paragraphs:
            for line in _wrap_text(para):
                c.drawString(60, y, line)
                y -= 18
            y -= 12

        c.showPage()
    c.save()


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("tests/sample_long.pdf")
    build_pdf(out)
    print(f"Generated {out}")
