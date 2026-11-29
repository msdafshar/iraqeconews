#!/bin/bash
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
    echo "[خطا] پایتون ۳ نصب نیست. لطفاً آن را نصب کنید."
    read -r -p "برای بستن Enter را فشار دهید..."
    exit 1
fi
echo "در حال دریافت اخبار اقتصادی عراق ..."
python3 news_aggregator.py
if [ -f "news.html" ]; then
    if command -v open >/dev/null 2>&1; then
        open news.html
    elif command -v xdg-open >/dev/null 2>&1; then
        xdg-open news.html
    fi
fi
