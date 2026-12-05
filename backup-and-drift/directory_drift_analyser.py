"""
Directory Drift Analyzer & Advisory Report
==========================================

Description:
    This tool compares a 'Source' directory against a 'Backup' directory to detect
    structural changes (folder moves or renames). Instead of relying on path names, 
    it fingerprints folders based on their total size and file count.

    It generates an "Advisory Report" suggesting where folders in the Backup 
    should be moved or renamed to match the Source. This helps avoid deleting 
    and re-copying gigabytes of data when you have simply reorganized your 
    source folders.

Note on Sync Tools (e.g. FreeFileSync):
    While FreeFileSync has a native "Use database file to detect changes" option,
    it only detects moves if you had already synced at least once with that
    tick-box enabled beforehand. This script works retroactively on any existing
    backup folder and remains completely independent of any specific sync tool.

Features:
    - Fingerprints folders by content (Total Size + File Count).
    - Ignores small folders based on a configurable threshold (MIN_DIR_SIZE_GB).
    - Read-only: Prints suggestions but makes no changes to the filesystem.
    - Ideal for analyzing "Data Drift" before running a heavy synchronization.

Usage:
    Update 'SOURCE_ROOT' and 'BACKUP_ROOT' variables and run.
"""

import os
from collections import defaultdict

# --- CONFIGURATION ---
SOURCE_ROOT = r"K:\My Documents"
BACKUP_ROOT = r"Z:\My Documents"
MIN_DIR_SIZE_GB = 0.001  # Threshold in GB (e.g. 0.5 for ~500MB, 0.001 for ~1MB)

def get_dir_stats(root_path):
    """Maps (size, file_count) -> [list of paths]"""
    stats_map = defaultdict(list)
    print(f"Scanning: {root_path}...")
    
    for root, dirs, files in os.walk(root_path):
        total_size = 0
        file_count = 0
        for f in files:
            fp = os.path.join(root, f)
            try:
                total_size += os.path.getsize(fp)
                file_count += 1
            except OSError: continue
            
        if total_size > (MIN_DIR_SIZE_GB * 1024**3):
            # We store the relative path to compare structure
            rel_path = os.path.relpath(root, root_path)
            stats_map[(total_size, file_count)].append({
                'rel_path': rel_path,
                'full_path': root,
                'size_gb': total_size / (1024**3)
            })
    return stats_map

def generate_advice():
    source_inventory = get_dir_stats(SOURCE_ROOT)
    backup_inventory = get_dir_stats(BACKUP_ROOT)
    
    # Flatten backup for quick lookup by fingerprint
    backup_fingerprints = { (k): v for k, v in backup_inventory.items() }
    
    advice_list = []

    for fingerprint, src_dirs in source_inventory.items():
        for src_dir in src_dirs:
            rel = src_dir['rel_path']
            
            # Check if this exact path exists on backup
            target_on_backup = os.path.join(BACKUP_ROOT, rel)
            if os.path.exists(target_on_backup):
                continue # Path matches, no advice needed
            
            # If path doesn't match, check if content exists elsewhere on backup
            if fingerprint in backup_fingerprints:
                potential_matches = backup_fingerprints[fingerprint]
                for match in potential_matches:
                    advice_list.append({
                        'size': src_dir['size_gb'],
                        'src_rel': rel,
                        'backup_rel': match['rel_path']
                    })

    # Sort by size descending
    advice_list.sort(key=lambda x: x['size'], reverse=True)

    print("\n" + "="*60)
    print(" REORGANIZATION ADVISORY REPORT (Descending by Size)")
    print("="*60)
    
    if not advice_list:
        print("No major structural drift detected.")
    else:
        for item in advice_list:
            print(f"\n[!] HIGH CONFIDENCE MATCH ({item['size']:.2f} GB)")
            print(f"    Source path: {item['src_rel']}")
            print(f"    Likely match on Backup: {item['backup_rel']}")
            print(f"    Action: Rename/Move Backup folder to match Source.")

if __name__ == "__main__":
    generate_advice()
