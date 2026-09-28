# MMLab Reporter Deployment Checklist
# Target: 192.168.20.245:1122 (SSH)
# URL: https://mmlab.uit.edu.vn/reporter

## 1. Local Preparation (DONE)
- [x] Frontend built with --base=/reporter/
- [x] Backend code supports /reporter/ subpath (SESSION_COOKIE_PATH, PUBLIC_BASE_URL)

## 2. Prepare deployment package

```bash
# Create tarball (run on Windows/local machine)
cd /mnt/mmlab2024nas/danh/khanhlm/mmlab_autoreport/MMLAB_Monthly_Report
tar --exclude='node_modules' \
    --exclude='.git' \
    --exclude='_backups' \
    --exclude='backups' \
    --exclude='*.pyc' \
    -czvf mmlab-reporter-deploy.tar.gz \
    backend/ frontend/dist/ deploy/ data/ secrets/ .env run_local.py setup_local.py
```

## 3. Upload to server

```bash
# Via SSH (adjust port if needed)
scp -P 1122 mmlab-reporter-deploy.tar.gz user@192.168.20.245:/tmp/

# Or if 1122 is the web port, use:
rsync -avz -e "ssh -p 1122" mmlab-reporter-deploy.tar.gz user@192.168.20.245:/tmp/
```

## 4. On the server (192.168.20.245)

```bash
# SSH into server
ssh -p 1122 user@192.168.20.245

# Extract and install
sudo su -
cd /opt
rm -rf mmlab-reporter  # if upgrading
mkdir -p mmlab-reporter
cd mmlab-reporter
tar -xzvf /tmp/mmlab-reporter-deploy.tar.gz

# Create user if needed
id mmlab || useradd --system --user-group --home-dir /opt/mmlab-reporter --shell /usr/sbin/nologin mmlab

# Set permissions
chown -R mmlab:mmlab /opt/mmlab-reporter
chmod 700 /opt/mmlab-reporter/secrets
chmod 600 /opt/mmlab-reporter/secrets/*.txt
chmod 600 /opt/mmlab-reporter/.env

# Create Python venv
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt

# Copy systemd service
cp deploy/mmlab-reporter.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now mmlab-reporter
systemctl status mmlab-reporter --no-pager

# Test API
curl --fail http://127.0.0.1:18080/api/health
```

## 5. Configure Nginx

Add to existing HTTPS server block for mmlab.uit.edu.vn:

```nginx
# Add this INSIDE the existing server {} block
include /etc/nginx/snippets/mmlab-reporter.conf;
```

Create the snippet:
```bash
sudo cp /opt/mmlab-reporter/deploy/nginx-reporter.conf /etc/nginx/snippets/
sudo nginx -t
sudo systemctl reload nginx
```

## 6. Update .env

Edit `/opt/mmlab-reporter/.env` with these values:

```env
APP_PORT=18080
APP_ORIGIN=https://mmlab.uit.edu.vn
PUBLIC_BASE_URL=https://mmlab.uit.edu.vn/reporter
SESSION_COOKIE_PATH=/reporter
COOKIE_SECURE=true
MAIL_MODE=smtp
# Keep: ADMIN_USER, GMAIL_MAILBOX, IMAP_FOLDER, POLL_SECONDS
# Keep any AUTO_REPLY_SINCE setting
```

Then restart: `sudo systemctl restart mmlab-reporter`

## 7. Verify

- https://mmlab.uit.edu.vn/reporter/ - Dashboard loads
- https://mmlab.uit.edu.vn/reporter/api/health - Returns {"ok":true}
- Admin login works
- Email links have correct /reporter/ base path

## 8. Logs

```bash
sudo journalctl -u mmlab-reporter -n 50 --no-pager
```
