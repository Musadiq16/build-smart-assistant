Put the 15 portfolio PDF files in this folder, with their original file names.

The agent reads the projects from demo_data/portfolios.csv (copied to data/portfolios.csv).
A PDF from this folder is the "Full portfolio" on the card under a portfolio answer. The "Quick summary" on the same
card is made from portfolios.csv and architects.csv (portfolio_pdf.py). Without a PDF the card says so.
What is inside a PDF is never sent to Gemini.

portfolio_manifest.csv lists the 15 files with pages, size and sha256: `uv run check_portfolios.py` compares them.
PDFs that architects upload go to portfolios/uploads/. The app never changes the 15 files here; a demo reset removes
the uploads, and these 15 are in use again.

The file names the agent looks for (column portfolio_file in architects.csv):

AR. MUJTABA SAEED PORTFOLIO 2018-2024.pdf
AR. SALMAN AHMED ARCHITECTURAL PORTFOLIO.pdf
Ar. Fahad's Portfolio - Arcubes profile.pdf
Ar. Haris Khan's Portfolio - updated.pdf
Ar. Ihsan Subhani's Portfolio.pdf
Ar. Kaleem's Portfolio.pdf
Ar. Marvi Mazhar's Portfolio.pdf
Ar. Misbahud Din Portfolio.pdf
Ar. Rehma's Portfolio.pdf
Ar. Saleem Ullah.pdf
Ar. Shawal-Khan-Portfolio.pdf
Ar. Tufail's Portfolio.pdf
Ar. Waqas Mazhar-Architecture-Portfolio.pdf
Architect Ahmed Mehmood _Portfolio.pdf
Portfolio-Areeba Ahmad.pdf

Never put a PDF from this folder or its subfolders on GitHub. Only this file and portfolio_manifest.csv are in git.
