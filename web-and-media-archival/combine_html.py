"""Offline HTML Bundler & Multi-Page Stitcher.

Converts browser "Webpage, Complete" saves (_files/_data folders) into
self-contained HTML files, or stitches multi-page local HTML directories into
a single portable HTML document. Local stylesheets, inline styles, and local
images/backgrounds are inlined as CSS/base64 data URIs, while embedded iframe
targets, scripts, and comments are excluded.

Usage:
    python combine_html.py [target_dir]
"""

import os
import re
import sys
import base64
import mimetypes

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

def combine_html(input_dir, specific_files=None, output_filename=None):
    if not os.path.isdir(input_dir):
        print(f"❌ Error: The folder path '{input_dir}' was not found.")
        return

    if specific_files:
        html_files = specific_files
    else:
        files = sorted(os.listdir(input_dir))
        html_files = [f for f in files if f.lower().endswith(('.html', '.htm'))]

        if not html_files:
            print("❓ No HTML files were found in the specified directory.")
            return

    # Determine output file path
    if output_filename:
        output_file = os.path.join(input_dir, output_filename)
    else:
        folder_name = os.path.basename(os.path.normpath(input_dir)).replace('_', ' ')
        if not folder_name:
            folder_name = "merged website"
            
        parent_dir = os.path.dirname(os.path.normpath(input_dir))
        output_file = os.path.join(parent_dir, f"{folder_name}.html")

        if 'merged_document.html' in html_files:
            html_files.remove('merged_document.html')
        # If the script was previously run and outputted into the same folder for some reason
        if f"{folder_name}.html" in html_files:
            html_files.remove(f"{folder_name}.html")

    # Detect iframes to exclude them from being treated as main pages
    re_iframe_src = re.compile(r'<i?frame[^>]*src=["\']([^"\']+\.html?)["\']', re.IGNORECASE)
    iframe_targets = set()
    for hf in html_files:
        try:
            with open(os.path.join(input_dir, hf), 'r', encoding='utf-8', errors='ignore') as f:
                content = f.read()
                matches = re_iframe_src.findall(content)
                for m in matches:
                    if not m.startswith(('http://', 'https://', '//', 'data:')):
                        iframe_targets.add(os.path.basename(m))
        except:
            pass

    original_count = len(html_files)
    html_files = [f for f in html_files if f not in iframe_targets]
    if len(html_files) < original_count:
        print(f"🔍 Excluded {original_count - len(html_files)} HTML files because they are embedded iframes (ads/widgets).")

    if not html_files:
        print("❓ No main HTML files left to process after excluding iframes.")
        return

    print(f"📂 Found {len(html_files)} main HTML files to process.")

    global_css = ""
    merged_body = ""
    global_body_attrs = ""
    global_doctype = ""

    # Regular expressions
    re_doctype = re.compile(r'<!DOCTYPE\s+[^>]+>', re.IGNORECASE)
    re_body = re.compile(r'<body([^>]*)>(.*)</body>', re.IGNORECASE | re.DOTALL)
    re_style = re.compile(r'<style[^>]*>(.*?)</style>', re.IGNORECASE | re.DOTALL)
    re_link = re.compile(r'<link[^>]*rel=["\']stylesheet["\'][^>]*href=["\']([^"\']+)["\'][^>]*>', re.IGNORECASE)
    
    # We will process image sources directly using regex
    # Match src="..." or background="..."
    re_src = re.compile(r'(src|background)=["\']([^"\']+)["\']', re.IGNORECASE)
    re_css_url = re.compile(r'url\([\'"]?([^\)\'"]+)[\'"]?\)', re.IGNORECASE)

    def process_css_content(css_content, base_dir):
        def css_url_replacer(match):
            img_path = match.group(1).strip()
            if img_path.startswith(('http://', 'https://', 'data:', '#')):
                return match.group(0)
            img_full_path = os.path.join(base_dir, img_path)
            b64 = get_base64_image(img_full_path)
            if b64:
                return f"url('{b64}')"
            return match.group(0)
        return re_css_url.sub(css_url_replacer, css_content)

    processed_css_files = set()

    for filename in html_files:
        print(f"📄 Stitching: {filename}...")
        file_path = os.path.join(input_dir, filename)
        
        try:
            with open(file_path, 'r', encoding='utf-8', errors='ignore') as infile:
                content = infile.read()
                
                # 0. Extract DOCTYPE (if any, from the first file that has one)
                if not global_doctype:
                    doctype_match = re_doctype.search(content)
                    if doctype_match:
                        global_doctype = doctype_match.group(0)

                # 1. Extract and process CSS from <link>
                links = re_link.findall(content)
                for css_file in links:
                    if css_file not in processed_css_files:
                        processed_css_files.add(css_file)
                        css_path = os.path.join(input_dir, css_file)
                        if os.path.exists(css_path):
                            try:
                                with open(css_path, 'r', encoding='utf-8', errors='ignore') as c_file:
                                    css_content = c_file.read()
                                    css_content = process_css_content(css_content, input_dir)
                                    global_css += f"\n/* From {css_file} */\n" + css_content + "\n"
                            except Exception as e:
                                print(f"⚠️ Could not read CSS {css_file}: {e}")

                # 2. Extract <style> blocks
                styles = re_style.findall(content)
                for style_content in styles:
                    style_content = process_css_content(style_content, input_dir)
                    global_css += f"\n/* Inline style from {filename} */\n" + style_content + "\n"

                # 3. Extract <body>
                body_match = re_body.search(content)
                if body_match:
                    body_attrs = body_match.group(1).strip()
                    if body_attrs and not global_body_attrs:
                        global_body_attrs = body_attrs
                    body_content = body_match.group(2)
                else:
                    # Fallback to entire content if no <body> tag is found
                    body_content = content
                    
                # 3.5. Strip out scripts, noscripts, and comments to prevent broken layouts
                body_content = re.sub(r'<script[^>]*>.*?(?:</script>|\Z)', '', body_content, flags=re.IGNORECASE | re.DOTALL)
                body_content = re.sub(r'<noscript[^>]*>.*?(?:</noscript>|\Z)', '', body_content, flags=re.IGNORECASE | re.DOTALL)
                body_content = re.sub(r'<!--.*?(?:-->|\Z)', '', body_content, flags=re.DOTALL)

                # 4. Inline Images/Backgrounds
                def replacer(match):
                    attr = match.group(1)
                    val = match.group(2)
                    # Ignore external URLs and anchors
                    if val.startswith(('http://', 'https://', 'data:', '#')):
                        return match.group(0)
                    
                    img_path = os.path.join(input_dir, val)
                    b64 = get_base64_image(img_path)
                    if b64:
                        return f'{attr}="{b64}"'
                    return match.group(0)

                body_content = re_src.sub(replacer, body_content)

                # Append to merged body
                merged_body += f"\n<!-- --- Start of {filename} --- -->\n"
                merged_body += body_content
                merged_body += "\n<hr>\n"
                
        except Exception as e:
            print(f"⚠️ Could not read {filename}: {e}")

    # Write final document
    try:
        with open(output_file, 'w', encoding='utf-8') as outfile:
            if global_doctype:
                outfile.write(global_doctype + '\n')
            outfile.write('<html>\n<head>\n<meta charset="UTF-8">\n')
            outfile.write('<style>\n')
            outfile.write(global_css)
            outfile.write('\n/* OVERRIDE TO ENSURE SCROLLING WORKS IF WIDGETS DISABLE IT */\n')
            outfile.write('html, body { overflow: auto !important; height: auto !important; position: static !important; visibility: visible !important; display: block !important; opacity: 1 !important; }\n')
            outfile.write('</style>\n</head>\n')
            
            if global_body_attrs:
                # If there are base64 backgrounds captured in the attributes, we'd need to convert them too, 
                # but usually backgrounds are in css or we can just apply our re_src logic to the attrs as well.
                def attr_replacer(match):
                    attr = match.group(1)
                    val = match.group(2)
                    if val.startswith(('http://', 'https://', 'data:', '#')): return match.group(0)
                    img_path = os.path.join(input_dir, val)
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
        # Remove quotes if user dragged and dropped
        if target_dir.startswith(('"', "'")) and target_dir.endswith(('"', "'")):
            target_dir = target_dir[1:-1]
            
    if not os.path.isdir(target_dir):
        print(f"❌ Error: The directory '{target_dir}' does not exist.")
        sys.exit(1)

    # Check if the target_dir itself contains HTML files
    files = os.listdir(target_dir)
    html_files = [f for f in files if f.lower().endswith(('.html', '.htm'))]
    
    webpage_complete_files = []
    normal_html_files = []
    
    for hf in html_files:
        base = os.path.splitext(hf)[0]
        if os.path.isdir(os.path.join(target_dir, f"{base}_files")) or \
           os.path.isdir(os.path.join(target_dir, f"{base}_data")):
            webpage_complete_files.append(hf)
        else:
            normal_html_files.append(hf)
            
    if webpage_complete_files:
        print(f"🔄 Found {len(webpage_complete_files)} 'Webpage, Complete' saves. Processing individually...")
        for hf in webpage_complete_files:
            base = os.path.splitext(hf)[0]
            # Output the file as base_standalone.html in the SAME directory
            combine_html(target_dir, specific_files=[hf], output_filename=f"{base}_standalone.html")
            
    # Then check for subdirectories (batch folder mode)
    subdirs = [os.path.join(target_dir, d) for d in files if os.path.isdir(os.path.join(target_dir, d))]
    
    # Exclude _files and _data directories that belong to webpage_complete_files
    valid_subdirs = []
    for sd in subdirs:
        basename = os.path.basename(sd)
        is_assets_dir = False
        for hf in webpage_complete_files:
            base_hf = os.path.splitext(hf)[0]
            if basename == f"{base_hf}_files" or basename == f"{base_hf}_data":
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
            # Only process if subdir contains html files
            subdir_files = os.listdir(subdir)
            if any(f.lower().endswith(('.html', '.htm')) for f in subdir_files):
                print(f"\n--- Processing website in: {os.path.basename(subdir)} ---")
                combine_html(subdir)
