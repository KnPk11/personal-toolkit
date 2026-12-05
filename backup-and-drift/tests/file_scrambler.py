"""
Sandbox File Scrambler (Test Helper for Directory Drift Tools)
==============================================================

Randomly redistributes files inside a dedicated test folder into generated
'Chaos_Group_XXX' subdirectories to verify pre-sync drift detection and
automated backup reorganisation. Only run on a disposable test copy!
"""

import os
import random
import shutil

# --- CONFIGURATION ---
TARGET_DIR = r"C:\Temp\Drift_Test_Sandbox"  # ONLY use this on a test folder first!
CHAOS_FOLDER_COUNT = 5

def create_chaos():
    print(f"--- Starting Subtle Scramble in {TARGET_DIR} ---")
    
    # 1. Gather all files
    all_files = []
    for root, _, filenames in os.walk(TARGET_DIR):
        for f in filenames:
            all_files.append(os.path.join(root, f))
    
    # 2. Create random chaos directories
    chaos_dirs = []
    for i in range(CHAOS_FOLDER_COUNT):
        d = os.path.join(TARGET_DIR, f"Chaos_Group_{random.randint(100, 999)}")
        os.makedirs(d, exist_ok=True)
        chaos_dirs.append(d)

    # 3. Randomly redistribute files
    for f_path in all_files:
        dest_dir = random.choice(chaos_dirs)
        dest_path = os.path.join(dest_dir, os.path.basename(f_path))
        
        if f_path != dest_path:
            try:
                shutil.move(f_path, dest_path)
                print(f"Scrambled: {os.path.basename(f_path)} -> {os.path.basename(dest_dir)}")
            except Exception as e:
                print(f"Error moving {f_path}: {e}")

if __name__ == "__main__":
    confirm = input(f"This will scramble files in {TARGET_DIR}. Type 'YES' to proceed: ")
    if confirm == "YES":
        create_chaos()
