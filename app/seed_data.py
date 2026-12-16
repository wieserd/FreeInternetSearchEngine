"""Curated starter educational documents seeded when the local index is empty."""

from __future__ import annotations

import sqlite3

from app.db import count_pages, upsert_page
from app.safesearch import extract_domain

SEED_PAGES: list[dict[str, str]] = [
    {
        "url": "https://simple.wikipedia.org/wiki/Photosynthesis",
        "title": "Photosynthesis — How Plants Make Food",
        "category": "Biology",
        "description": "Learn how green plants, algae, and some bacteria convert sunlight, water, and carbon dioxide into glucose and oxygen.",
        "headings": "Light-dependent reactions; Calvin cycle; Chlorophyll; Importance for Earth",
        "body": (
            "Photosynthesis is the biological process used by plants, algae, and cyanobacteria to turn light energy "
            "into chemical energy. Inside plant cells, organelles called chloroplasts contain chlorophyll, the green "
            "pigment that absorbs sunlight. Through tiny leaf openings called stomata, plants take in carbon dioxide "
            "from the air and combine it with water absorbed by the roots. The chemical equation is 6CO2 + 6H2O + light "
            "-> C6H12O6 (glucose) + 6O2 (oxygen). Oxygen is released into the atmosphere, supporting almost all "
            "aerobic life on Earth."
        ),
    },
    {
        "url": "https://science.nasa.gov/solar-system/",
        "title": "Our Solar System — Planets, Moons, and the Sun",
        "category": "Astronomy",
        "description": "Explore the eight planets orbiting the Sun, dwarf planets like Pluto, the asteroid belt, and icy Kuiper Belt objects.",
        "headings": "Inner rocky planets; Gas giants; Ice giants; Dwarf planets",
        "body": (
            "The Solar System formed about 4.6 billion years ago from a rotating cloud of gas and dust. At its center "
            "is the Sun, a G-type main-sequence star holding more than 99.8 percent of the system's mass. The four "
            "inner terrestrial planets—Mercury, Venus, Earth, and Mars—have rocky surfaces. Beyond the asteroid belt "
            "orbit the gas giants Jupiter and Saturn, followed by the ice giants Uranus and Neptune. Further out lies "
            "the Kuiper Belt, home to Pluto, Eris, and many comets."
        ),
    },
    {
        "url": "https://openstax.org/books/biology-2e/pages/4-3-eukaryotic-cells",
        "title": "Cell Structure and Organelles (Eukaryotic & Prokaryotic Cells)",
        "category": "Biology",
        "description": "Compare prokaryotic and eukaryotic cells and study the nucleus, mitochondria, ribosomes, endoplasmic reticulum, and cell membrane.",
        "headings": "Nucleus; Mitochondria; Ribosomes; Chloroplasts and cell walls",
        "body": (
            "All living organisms are made of cells, the basic structural and functional units of life. Prokaryotic "
            "cells such as bacteria lack a membrane-bound nucleus, whereas eukaryotic cells in plants, animals, "
            "fungi, and protists contain specialized organelles. The nucleus stores DNA and coordinates gene "
            "expression. Mitochondria produce ATP energy through cellular respiration. Ribosomes synthesize proteins, "
            "and the Golgi apparatus packages molecules for transport. Plant cells also possess a rigid cellulose "
            "cell wall, a large central vacuole, and chloroplasts."
        ),
    },
    {
        "url": "https://simple.wikipedia.org/wiki/DNA",
        "title": "DNA and Genetics — The Blueprint of Heredity",
        "category": "Biology",
        "description": "Understand deoxyribonucleic acid (DNA), the double-helix molecule carrying genetic instructions across generations.",
        "headings": "Double helix structure; Base pairing; Genes and chromosomes; Replication",
        "body": (
            "Deoxyribonucleic acid, or DNA, is a long double-helix molecule that carries genetic instructions for "
            "growth, development, and reproduction. Each DNA strand is built from nucleotides containing a sugar, "
            "a phosphate group, and one of four nitrogenous bases: adenine (A), thymine (T), cytosine (C), and "
            "guanine (G). Adenine pairs with thymine, and cytosine pairs with guanine. Segments of DNA called genes "
            "encode instructions for making proteins, packaged tightly into chromosomes inside the cell nucleus."
        ),
    },
    {
        "url": "https://openstax.org/books/college-physics-2e/pages/4-1-development-of-force-concept",
        "title": "Newton's Laws of Motion — Inertia, Force, and Reaction",
        "category": "Physics",
        "description": "Study Sir Isaac Newton's three laws of motion explaining inertia, F = ma, and equal-and-opposite action-reaction pairs.",
        "headings": "First Law: Inertia; Second Law: F = ma; Third Law: Action and Reaction",
        "body": (
            "Isaac Newton formulated three foundational laws of classical mechanics in 1687. Newton's First Law "
            "states that an object at rest stays at rest and an object in motion stays in uniform motion unless acted "
            "upon by a net external force (inertia). Newton's Second Law defines force as mass times acceleration "
            "(F = m * a). Newton's Third Law states that for every action force there is an equal and opposite "
            "reaction force, explaining how rockets launch and swimmers push through water."
        ),
    },
    {
        "url": "https://www.noaa.gov/education/resource-collections/freshwater/water-cycle",
        "title": "The Water Cycle — Evaporation, Condensation, and Precipitation",
        "category": "Earth Science",
        "description": "Follow water as it moves continuously through Earth's oceans, atmosphere, glaciers, rivers, and groundwater.",
        "headings": "Evaporation and transpiration; Condensation; Precipitation; Runoff and aquifers",
        "body": (
            "The hydrologic cycle describes the continuous movement of water on, above, and below Earth's surface. "
            "Solar energy warms oceans, lakes, and soil, driving evaporation and plant transpiration into water vapor. "
            "As warm moist air rises and cools, vapor undergoes condensation around microscopic particles to form "
            "clouds and fog. When droplets grow heavy enough, precipitation falls as rain, snow, sleet, or hail, "
            "returning water via surface runoff and underground aquifers."
        ),
    },
    {
        "url": "https://www.nationalgeographic.org/encyclopedia/ecosystem/",
        "title": "Ecosystems, Food Webs, and Biodiversity",
        "category": "Earth Science",
        "description": "Discover how producers, consumers, decomposers, and abiotic factors interact within terrestrial and aquatic ecosystems.",
        "headings": "Biotic and abiotic factors; Trophic levels; Carbon cycle; Conservation",
        "body": (
            "An ecosystem consists of a community of living organisms interacting with non-living physical components "
            "such as sunlight, water, soil, and climate. Producers like plants capture solar energy; primary consumers "
            "eat plants; secondary and tertiary consumers occupy higher trophic levels; and decomposers such as fungi "
            "and bacteria recycle nutrients back into the soil. High biodiversity helps ecosystems recover from "
            "environmental disturbances and climate shifts."
        ),
    },
    {
        "url": "https://www.khanacademy.org/math/geometry/hs-geo-trig/hs-geo-pyth-theorem/a/pythagorean-theorem-intro",
        "title": "The Pythagorean Theorem — Right Triangles Explained",
        "category": "Mathematics",
        "description": "Understand why a^2 + b^2 = c^2 holds for every right triangle and how to solve for missing side lengths.",
        "headings": "Legs and hypotenuse; Formula a^2 + b^2 = c^2; Pythagorean triples; Applications",
        "body": (
            "In Euclidean geometry, the Pythagorean theorem states that in any right-angled triangle, the square of "
            "the length of the hypotenuse c (the side opposite the 90-degree angle) equals the sum of the squares of "
            "the other two legs a and b: a^2 + b^2 = c^2. Common integer examples called Pythagorean triples include "
            "(3, 4, 5), (5, 12, 13), and (8, 15, 17). The theorem is widely used in distance formulas, architecture, "
            "navigation, and trigonometry."
        ),
    },
    {
        "url": "https://www.khanacademy.org/math/algebra/x2f8bb11595b61c86:quadratic-functions-equations",
        "title": "Quadratic Equations and the Quadratic Formula",
        "category": "Mathematics",
        "description": "Solve ax^2 + bx + c = 0 by factoring, completing the square, or applying the quadratic formula and discriminant.",
        "headings": "Standard form; Factoring; The Quadratic Formula; The Discriminant",
        "body": (
            "A quadratic equation has the standard form ax^2 + bx + c = 0, where a is not equal to zero. Its graph is "
            "a parabola opening upward when a > 0 or downward when a < 0. Solutions (roots) can be found by factoring, "
            "completing the square, or using the quadratic formula: x = (-b +/- sqrt(b^2 - 4ac)) / (2a). The "
            "expression b^2 - 4ac is the discriminant: positive values give two real roots, zero gives one repeated "
            "real root, and negative values yield complex roots."
        ),
    },
    {
        "url": "https://simple.wikipedia.org/wiki/Prime_number",
        "title": "Prime Numbers and the Fundamental Theorem of Arithmetic",
        "category": "Mathematics",
        "description": "Learn what prime numbers are, how the Sieve of Eratosthenes finds them, and why primes power modern cryptography.",
        "headings": "Definition; Sieve of Eratosthenes; Euclid's proof; Cryptography",
        "body": (
            "A prime number is a natural number greater than 1 that has exactly two positive divisors: 1 and itself. "
            "The smallest primes are 2, 3, 5, 7, 11, 13, 17, and 19, with 2 being the only even prime. According to "
            "the Fundamental Theorem of Arithmetic, every integer greater than 1 can be factored uniquely into prime "
            "numbers. Euclid proved more than two thousand years ago that there are infinitely many primes, and large "
            "primes now underpin RSA public-key encryption."
        ),
    },
    {
        "url": "https://www.britannica.com/event/Renaissance",
        "title": "The Renaissance — Art, Humanism, and Scientific Inquiry",
        "category": "History",
        "description": "Explore the European cultural rebirth from the 14th to 17th centuries, humanism, printing press, and scientific breakthroughs.",
        "headings": "Origins in Italy; Humanism; Printing press; Art and science",
        "body": (
            "The Renaissance was a period of cultural, artistic, political, and scientific renewal in Europe roughly "
            "spanning the 14th through the 17th centuries. Beginning in Italian city-states such as Florence and Venice, "
            "scholars revived classical Greek and Roman texts and promoted humanism. Johannes Gutenberg's movable-type "
            "printing press accelerated the spread of books and literacy. Key figures include Leonardo da Vinci, "
            "Michelangelo, Galileo Galilei, and Nicolaus Copernicus."
        ),
    },
    {
        "url": "https://www.smithsonianmag.com/history/ancient-mesopotamia-cradle-civilization/",
        "title": "Ancient Mesopotamia — Writing, Law, and Early Cities",
        "category": "History",
        "description": "Discover Sumer, Babylon, cuneiform writing, irrigation along the Tigris and Euphrates, and Hammurabi's Code.",
        "headings": "Fertile Crescent; Cuneiform; Ziggurats; Code of Hammurabi",
        "body": (
            "Located between the Tigris and Euphrates rivers in modern-day Iraq and surrounding regions, Mesopotamia "
            "is often called the cradle of civilization. Beginning around 3500 BCE, Sumerian cities such as Ur and "
            "Uruk built irrigation canals, monumental temples called ziggurats, and developed cuneiform—one of the "
            "earliest writing systems pressed into clay tablets. Later Babylonian ruler Hammurabi compiled an "
            "influential written legal code inscribed on stone steles."
        ),
    },
    {
        "url": "https://simple.wikipedia.org/wiki/Industrial_Revolution",
        "title": "The Industrial Revolution — Steam Power and Mechanization",
        "category": "History",
        "description": "Examine how steam engines, textile mills, railways, and factory production transformed society from 1760 onward.",
        "headings": "Textile mechanization; Steam engine; Urbanization; Social impact",
        "body": (
            "The Industrial Revolution marked the transition from hand production methods to machine-driven factories, "
            "beginning in Great Britain in the mid-18th century and spreading across Europe, North America, and the "
            "world. Inventions such as James Watt's improved steam engine, mechanized spinning jennies, iron smelting, "
            "and steam locomotives dramatically increased manufacturing output and reshaped work, cities, and global "
            "trade."
        ),
    },
    {
        "url": "https://developer.mozilla.org/en-US/docs/Learn/Common_questions/Web_mechanics/How_does_the_Internet_work",
        "title": "How the Internet Works — Packets, DNS, HTTP, and Routers",
        "category": "Computer Science",
        "description": "Understand IP addresses, Domain Name System (DNS) lookups, TCP/IP packet routing, and HTTPS encryption.",
        "headings": "Networks and routers; IP addresses and DNS; TCP/IP packets; HTTP and HTTPS",
        "body": (
            "The Internet is a global network of interconnected computer networks communicating through standardized "
            "protocols. When you visit a website, your device queries the Domain Name System (DNS) to translate a "
            "human-readable domain name into an IP address. Data is split into small packets routed across fiber-optic "
            "cables and routers using TCP/IP. Web browsers exchange requests and HTML pages over HTTP or encrypted "
            "HTTPS using TLS certificates."
        ),
    },
    {
        "url": "https://simple.wikipedia.org/wiki/Algorithm",
        "title": "Algorithms and Data Structures — Problem Solving in CS",
        "category": "Computer Science",
        "description": "Learn how step-by-step algorithms, sorting, binary search, and Big-O notation measure computational efficiency.",
        "headings": "What is an algorithm?; Binary search; Sorting; Big-O complexity",
        "body": (
            "An algorithm is a finite, unambiguous sequence of instructions used to solve a problem or perform a "
            "computation. Computer scientists pair algorithms with data structures such as arrays, hash tables, trees, "
            "and graphs. For example, binary search locates a target in a sorted list in O(log n) steps by repeatedly "
            "halving the search interval, whereas merge sort sorts n items reliably in O(n log n) time."
        ),
    },
    {
        "url": "https://simple.wikipedia.org/wiki/William_Shakespeare",
        "title": "William Shakespeare — Plays, Sonnets, and Literary Legacy",
        "category": "Literature",
        "description": "Overview of William Shakespeare's tragedies, comedies, histories, and 154 sonnets in Elizabethan England.",
        "headings": "Early life in Stratford; Globe Theatre; Major plays; Sonnets",
        "body": (
            "William Shakespeare (1564–1616) was an English playwright, poet, and actor widely regarded as one of the "
            "greatest writers in the English language. Performing at London's Globe Theatre, he wrote roughly 39 plays "
            "and 154 sonnets. His famous tragedies include Hamlet, Macbeth, Othello, and Romeo and Juliet, while his "
            "comedies include A Midsummer Night's Dream and Twelfth Night. His works explore ambition, justice, love, "
            "and human nature."
        ),
    },
]


def seed_if_empty(conn: sqlite3.Connection) -> int:
    """Populate starter educational documents if the pages table has zero rows."""
    if count_pages(conn) > 0:
        return 0
    inserted = 0
    for item in SEED_PAGES:
        url = item["url"]
        upsert_page(
            conn,
            url=url,
            canonical_url=url,
            domain=extract_domain(url),
            title=item["title"],
            description=item["description"],
            headings=item["headings"],
            body=item["body"],
            category=item["category"],
            source_type="seed",
            http_status=200,
        )
        inserted += 1
    return inserted
