#!/bin/sh
# Download the 20 quarterly H-1B/LCA disclosure files (FY2022 to FY2026) from the Department of Labor into data/.
# Source page: https://www.dol.gov/agencies/eta/foreign-labor/performance  (about 1.8 GB in total)
# Run from the project root:  sh code/00_download_lca.sh   then   python3 code/01_lca_to_parquet.py data
mkdir -p data
for FY in 2022 2023 2024 2025 2026; do
  for Q in 1 2 3 4; do
    F="LCA_Disclosure_Data_FY${FY}_Q${Q}.xlsx"
    [ -s "data/$F" ] && continue
    if [ "$FY" = "2026" ]; then U="https://www.dol.gov/media/$F"; else U="https://www.dol.gov/sites/dolgov/files/ETA/oflc/pdfs/$F"; fi
    echo "downloading $F"
    curl -L --fail --retry 3 -o "data/$F" "$U" || rm -f "data/$F"
  done
done
