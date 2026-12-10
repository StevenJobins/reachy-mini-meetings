#!/bin/sh
# Prints both A1 posters (841 x 594 mm) with headless Chrome. Needs internet for the Barlow font.
#   poster-a1.pdf          technical version (index.html, plots from figures.py)
#   poster-classic-a1.pdf  the same content as a plain academic poster (classic.html, POSTER_STYLE=classic figures.py)
#   poster-product-a1.pdf  product version (product.html, no plots)
#   poster-product-a1-portrait.pdf  the same, A1 portrait (product-portrait.html)
cd "$(dirname "$0")"
chrome="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
for pair in "index.html poster-a1.pdf" "classic.html poster-classic-a1.pdf" "product.html poster-product-a1.pdf" "product-portrait.html poster-product-a1-portrait.pdf"; do
  set -- $pair
  "$chrome" --headless=new --disable-gpu --no-pdf-header-footer --virtual-time-budget=8000 \
    --print-to-pdf="$PWD/$2" "file://$PWD/$1" 2>/dev/null
done
