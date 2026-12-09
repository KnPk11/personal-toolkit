"""Offline HTML Bundler & Multi-Page Stitcher.

Converts browser "Webpage, Complete" saves (_files, _data, or " files" folders)
into self-contained HTML files, or stitches multi-page local HTML directories
into a single portable HTML document. Local stylesheets, inline styles, and
local images/backgrounds are inlined as CSS/base64 data URIs while preserving
external stylesheet links, skipping embedded iframe targets and title-less
fragments, and deduplicating near-identical pages.

Usage:
    python combine_html.py [target_dir]
"""

import os
import re
import sys
import base64
import mimetypes
import difflib

def get_base64_image(file_path):
    if not os.path.exists(file_path):
        return None
    mime_type, _ = mimetypes.guess_type(file_path)
    if not mime_type:
        mime_type = 'image/jpeg'
    try:
        with open(file_path, 'rb') as img_file:
            b64_data = base64.b64encode(img_file.read()).decode('utf-8')
            return f"data:{mime_type};base64,{b64_data}"
    except Exception:
        return None

def combine_html(html_dir, asset_dir=None, specific_files=None, output_filename=None):
    if not os.path.isdir(html_dir):
        print(f"❌ Error: The folder path '{html_dir}' was not found.")
        return

    if not asset_dir:
        asset_dir = html_dir

    if specific_files:
        html_files = specific_files
    else:
        files = sorted(os.listdir(html_dir))
        html_files = [f for f in files if f.lower().endswith(('.html', '.htm'))]

        if not html_files:
            print("❓ No HTML files were found in the specified directory.")
            return

    # Determine output file path
    if output_filename:
        output_file = os.path.join(html_dir, output_filename.replace('_', ' '))
    else:
        folder_name = os.path.basename(os.path.normpath(html_dir)).replace('_', ' ')
        if not folder_name:
            folder_name = "merged website"
            
        parent_dir = os.path.dirname(os.path.normpath(html_dir))
        output_file = os.path.join(parent_dir, f"{folder_name}.html")

        if 'merged document.html' in html_files:
            html_files.remove('merged document.html')
        if 'merged_document.html' in html_files:
            html_files.remove('merged_document.html')
        if f"{folder_name}.html" in html_files:
            html_files.remove(f"{folder_name}.html")

    re_asset_src = re.compile(r'\b(?:src|data|background)=["\']([^"\']+\.html?)["\']', re.IGNORECASE)
    re_title = re.compile(r'<title[^>]*>.*?</title>', re.IGNORECASE | re.DOTALL)
    iframe_targets = set()
    for hf in html_files:
        try:
            with open(os.path.join(html_dir, hf), 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
            for match in re_asset_src.finditer(content):
                target = match.group(1).split('#')[0]
                iframe_targets.add(target.lower())
        except Exception:
            pass

    re_css_url = re.compile(r'url\((["\']?)([^)"\']+)\1\)', re.IGNORECASE)
    def process_css_content(css_content, base_dir):
        def css_url_replacer(match):
            img_path = match.group(2).strip()
            if img_path.startswith(('http://', 'https://', 'data:', '#')):
                return match.group(0)
            img_full_path = os.path.join(base_dir, img_path)
            b64 = get_base64_image(img_full_path)
            if b64:
                return f"url('{b64}')"
            return match.group(0)
        return re_css_url.sub(css_url_replacer, css_content)

    global_css = ""
    merged_body = ""
    global_body_attrs = ""
    global_doctype = ""
    global_html_tag = "<html>"
    global_ext_links = set()
    processed_css_files = set()
    
    seen_body_texts = []

    re_doctype = re.compile(r'(<!DOCTYPE[^>]*>)', re.IGNORECASE)
    re_html = re.compile(r'(<html[^>]*>)', re.IGNORECASE)
    re_style = re.compile(r'<style[^>]*>(.*?)</style>', re.IGNORECASE | re.DOTALL)
    re_body = re.compile(r'<body([^>]*)>(.*)</body>', re.IGNORECASE | re.DOTALL)
    re_src = re.compile(r'\b(src|background)=["\']([^"\']+)["\']', re.IGNORECASE)
    re_link_ext = re.compile(r'<link[^>]*rel=["\']stylesheet["\'][^>]*href=["\']((?:https?:)?//[^"\']+)["\'][^>]*>', re.IGNORECASE)
    re_link_local = re.compile(r'<link[^>]*rel=["\']stylesheet["\'][^>]*href=["\'](?!https?://|//|data:)([^"\']+)["\'][^>]*>', re.IGNORECASE)

    for filename in html_files:
        if filename.lower() in iframe_targets:
            print(f"⏭️ Skipping {filename} (appears to be an iframe/asset).")
            continue
            
        try:
            with open(os.path.join(html_dir, filename), 'r', encoding='utf-8', errors='ignore') as infile:
                content = infile.read()

                if not re_title.search(content):
                    print(f"⏭️ Skipping {filename} (no <title> found, likely a widget or fragment).")
                    continue
                    
                if not global_doctype:
                    doctype_match = re_doctype.search(content)
                    if doctype_match:
                        global_doctype = doctype_match.group(1)
                
                if global_html_tag == "<html>":
                    html_match = re_html.search(content)
                    if html_match:
                        global_html_tag = html_match.group(1)

                ext_links = re_link_ext.findall(content)
                for ext_url in ext_links:
                    global_ext_links.add(ext_url)

                local_links = re_link_local.findall(content)
                for rel_url in local_links:
                    # Resolve CSS path relative to the HTML file's directory
                    css_path = os.path.normpath(os.path.join(html_dir, rel_url))
                    if css_path not in processed_css_files:
                        processed_css_files.add(css_path)
                        try:
                            with open(css_path, 'r', encoding='utf-8', errors='ignore') as cf:
                                css_content = cf.read()
                                css_base_dir = os.path.dirname(css_path)
                                css_content = process_css_content(css_content, css_base_dir)
                                global_css += f"\n/* From {rel_url} */\n" + css_content + "\n"
                        except Exception as e:
                            print(f"⚠️ Could not read CSS {rel_url}: {e}")

                styles = re_style.findall(content)
                for style_content in styles:
                    style_content = process_css_content(style_content, html_dir)
                    global_css += f"\n/* Inline style from {filename} */\n" + style_content + "\n"

                body_match = re_body.search(content)
                if body_match:
                    body_attrs = body_match.group(1).strip()
                    if body_attrs and not global_body_attrs:
                        global_body_attrs = body_attrs
                    body_content = body_match.group(2)
                else:
                    body_content = content
                    
                body_content = re.sub(r'<script[^>]*>.*?</script>', '', body_content, flags=re.IGNORECASE | re.DOTALL)
                body_content = re.sub(r'<noscript[^>]*>.*?</noscript>', '', body_content, flags=re.IGNORECASE | re.DOTALL)
                body_content = re.sub(r'<!--.*?-->', '', body_content, flags=re.DOTALL)

                def replacer(match):
                    attr = match.group(1)
                    val = match.group(2)
                    if val.startswith(('http://', 'https://', 'data:', '#')):
                        return match.group(0)
                    
                    img_path = os.path.normpath(os.path.join(html_dir, val))
                    b64 = get_base64_image(img_path)
                    if b64:
                        return f'{attr}="{b64}"'
                    return match.group(0)

                body_content = re_src.sub(replacer, body_content)

                raw_text = re.sub(r'<[^>]+>', ' ', body_content)
                normalized_text = re.sub(r'\s+', ' ', raw_text).strip()
                
                if len(normalized_text) > 100:
                    is_duplicate = False
                    for seen_text in seen_body_texts:
                        if difflib.SequenceMatcher(None, normalized_text, seen_text).ratio() > 0.95:
                            is_duplicate = True
                            break
                    if is_duplicate:
                        print(f"⏭️ Skipping {filename} (duplicate content detected).")
                        continue
                    seen_body_texts.append(normalized_text)

                merged_body += f"\n<!-- --- Start of {filename} --- -->\n"
                merged_body += body_content
                merged_body += "\n<hr>\n"
                
        except Exception as e:
            print(f"⚠️ Could not read {filename}: {e}")

    try:
        with open(output_file, 'w', encoding='utf-8') as outfile:
            if global_doctype:
                outfile.write(global_doctype + '\n')
            outfile.write(f'{global_html_tag}\n<head>\n<meta charset="UTF-8">\n')
            
            # Inject external stylesheet links that were not downloaded locally
            for ext_link in global_ext_links:
                outfile.write(f'<link rel="stylesheet" href="{ext_link}" type="text/css" />\n')
                
            outfile.write('<style>\n')
            outfile.write(global_css)
            outfile.write('</style>\n</head>\n')
            
            if global_body_attrs:
                def attr_replacer(match):
                    attr = match.group(1)
                    val = match.group(2)
                    if val.startswith(('http://', 'https://', 'data:', '#')): return match.group(0)
                    img_path = os.path.normpath(os.path.join(html_dir, val))
                    b64 = get_base64_image(img_path)
                    if b64: return f'{attr}="{b64}"'
                    return match.group(0)
                
                global_body_attrs = re_src.sub(attr_replacer, global_body_attrs)
                outfile.write(f'<body {global_body_attrs}>\n')
            else:
                outfile.write('<body>\n')
                
            outfile.write(merged_body)
            outfile.write('\n</body>\n</html>')
            
        print(f"✅ Success! Created '{output_file}' with {len(html_files)} files.")
    except Exception as e:
        print(f"❌ Failed to write output file: {e}")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        target_dir = sys.argv[1]
    else:
        target_dir = input("📁 Enter the path to the folder containing HTML files (or a parent folder of multiple websites): ").strip()
        if target_dir.startswith(('"', "'")) and target_dir.endswith(('"', "'")):
            target_dir = target_dir[1:-1]
            
    if not os.path.isdir(target_dir):
        print(f"❌ Error: The directory '{target_dir}' does not exist.")
        sys.exit(1)

    files = os.listdir(target_dir)
    html_files = [f for f in files if f.lower().endswith(('.html', '.htm'))]
    
    webpage_complete_files = []
    normal_html_files = []
    
    for hf in html_files:
        base = os.path.splitext(hf)[0]
        # Common suffixes for 'Webpage, Complete' folders
        if os.path.isdir(os.path.join(target_dir, f"{base}_files")) or \
           os.path.isdir(os.path.join(target_dir, f"{base}_data")) or \
           os.path.isdir(os.path.join(target_dir, f"{base} files")):
            webpage_complete_files.append(hf)
        else:
            normal_html_files.append(hf)
            
    if webpage_complete_files:
        print(f"🔄 Found {len(webpage_complete_files)} 'Webpage, Complete' saves. Processing individually...")
        for hf in webpage_complete_files:
            base = os.path.splitext(hf)[0]
            # Try to find the exact asset folder name
            asset_dir = None
            for suffix in ["_files", "_data", " files"]:
                if os.path.isdir(os.path.join(target_dir, f"{base}{suffix}")):
                    asset_dir = os.path.join(target_dir, f"{base}{suffix}")
                    break
            
            output_name = f"{base} standalone.html".replace('_', ' ')
            combine_html(target_dir, asset_dir=asset_dir, specific_files=[hf], output_filename=output_name)
            
    # Then check for subdirectories (batch folder mode)
    subdirs = [os.path.join(target_dir, d) for d in files if os.path.isdir(os.path.join(target_dir, d))]
    
    # Exclude _files and _data directories that belong to webpage_complete_files
    valid_subdirs = []
    for sd in subdirs:
        basename = os.path.basename(sd)
        is_assets_dir = False
        for hf in webpage_complete_files:
            base_hf = os.path.splitext(hf)[0]
            if basename in [f"{base_hf}_files", f"{base_hf}_data", f"{base_hf} files"]:
                is_assets_dir = True
                break
        if not is_assets_dir:
            valid_subdirs.append(sd)
            
    if normal_html_files:
        # Single website mode (stitch all normal HTML files together)
        combine_html(target_dir, specific_files=normal_html_files)
    elif valid_subdirs:
        print(f"🔄 Checking {len(valid_subdirs)} subdirectories for website parts...")
        for subdir in valid_subdirs:
            subdir_files = os.listdir(subdir)
            if any(f.lower().endswith(('.html', '.htm')) for f in subdir_files):
                print(f"\n--- Processing website in: {os.path.basename(subdir)} ---")
                combine_html(subdir)
