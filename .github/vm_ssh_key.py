#!/usr/bin/env python3
"""Add or remove this runner's expiring SSH key without overwriting VM metadata."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request


def main():
    action = sys.argv[1]
    if action not in ('add', 'remove'):
        raise ValueError('expected add or remove')
    values = {}
    for line in Path('backend/.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1)
            values[key] = value.strip().strip("'\"")
    project, zone, instance, user = (values[k] for k in ('GCP_PROJECT', 'VM_ZONE', 'VM_NAME', 'VM_USER'))
    key_path = Path.home() / '.ssh' / 'google_compute_engine'
    if action == 'add':
        subprocess.run(['ssh-keygen', '-q', '-t', 'ed25519', '-N', '', '-f', str(key_path)], check=True)
    if not key_path.with_suffix('.pub').exists():
        if action == 'remove':
            return
        raise RuntimeError('SSH public key not found')
    public_key = key_path.with_suffix('.pub').read_text().strip().split()[:2]
    key_prefix = f"{user}:{' '.join(public_key)}"
    expires = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=30)).strftime('%Y-%m-%dT%H:%M:%S+0000')
    entry = key_prefix + ' google-ssh ' + json.dumps({'userName': user, 'expireOn': expires}, separators=(',', ':'))
    token = subprocess.check_output(['gcloud', 'auth', 'print-access-token'], text=True).strip()
    base = f'https://compute.googleapis.com/compute/v1/projects/{project}/zones/{zone}'

    def request(url, data=None):
        payload = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=payload, headers={'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.load(response)

    for attempt in range(4):
        metadata = request(f'{base}/instances/{instance}')['metadata']
        items = metadata.get('items', [])
        ssh_item = next((item for item in items if item['key'] == 'ssh-keys'), None)
        lines = (ssh_item or {}).get('value', '').splitlines()
        lines = [line for line in lines if not line.startswith(key_prefix + ' ')]
        if action == 'add':
            lines.append(entry)
        if ssh_item is None:
            ssh_item = {'key': 'ssh-keys'}
            items.append(ssh_item)
        ssh_item['value'] = '\n'.join(lines)
        try:
            operation = request(f'{base}/instances/{instance}/setMetadata', {'fingerprint': metadata['fingerprint'], 'items': items})
            break
        except urllib.error.HTTPError as exc:
            if exc.code != 412 or attempt == 3:
                raise
    for _ in range(60):
        result = request(f"{base}/operations/{operation['name']}")
        if result['status'] == 'DONE':
            if 'error' in result:
                raise RuntimeError(result['error'])
            return
        time.sleep(1)
    raise TimeoutError('VM metadata update did not finish')


if __name__ == '__main__':
    main()
