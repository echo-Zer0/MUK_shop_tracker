#!/bin/bash
set -e

cd /var/www/shop-tracker
git pull origin main
./venv/bin/pip install -r requirements.txt
sudo systemctl restart shop-tracker
sudo systemctl status shop-tracker --no-pager
