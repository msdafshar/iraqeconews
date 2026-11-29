@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ============================================
echo   مرکز اخبار اقتصادی عراق - در حال دریافت اخبار...
echo ============================================
set "PYCMD=python"
where python >nul 2>&1
if errorlevel 1 (
    set "PYCMD=py"
    where py >nul 2>&1
    if errorlevel 1 (
        echo.
        echo  [خطا] پایتون نصب نیست.
        echo  لطفاً ابتدا پایتون را از سایت python.org نصب کنید
        echo  و هنگام نصب گزینهٔ Add Python to PATH را علامت بزنید.
        echo.
        pause
        exit /b 1
    )
)
%PYCMD% news_aggregator.py
if exist "%~dp0news.html" (
    start "" "%~dp0news.html"
) else (
    echo  [خطا] ساخت صفحهٔ اخبار ناموفق بود.
)
timeout /t 3 >nul
