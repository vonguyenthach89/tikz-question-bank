import os
import sys
import json
import hashlib
import subprocess
import tempfile
from google.oauth2.service_account import Credentials
import gspread

SPREADSHEET_KEY = os.environ.get("SPREADSHEET_KEY", "")

# Xác định thư mục gốc của repo (lấy thư mục cha của thư mục scripts hiện tại)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(SCRIPT_DIR, ".."))
OUTPUT_DIR = os.path.join(REPO_ROOT, "images")

def compile_tikz_to_svg(tikz_code):
    """
    Biên dịch mã TikZ thực tế thành SVG bằng pdflatex và pdf2svg trên Ubuntu runner.
    Lưu trực tiếp vào thư mục images/ nằm ở gốc repository.
    """
    try:
        # Đảm bảo thư mục images luôn tồn tại ở gốc repository
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        
        # Tự động vá lỗi gõ nhầm chính tả \begin{tikpicture} thành \begin{tikzpicture}
        tikz_code = tikz_code.replace("\\begin{tikpicture}", "\\begin{tikzpicture}")
        tikz_code = tikz_code.replace("\\end{tikpicture}", "\\end{tikzpicture}")

        # Tạo mã hash MD5 cố định từ mã TikZ để làm tên file SVG
        tikz_hash = hashlib.md5(tikz_code.encode('utf-8')).hexdigest()
        svg_filename = f"{tikz_hash}.svg"
        svg_path = os.path.join(OUTPUT_DIR, svg_filename)
        
        # Nếu file SVG đã biên dịch trước đó, bỏ qua không dịch lại
        if os.path.exists(svg_path):
            print(f"⏩ Đã có sẵn file: {svg_filename} (Bỏ qua biên dịch)")
            return True

        # Cấu trúc Template LaTeX chuẩn cho TikZ / tkz-tab / tkz-euclide / fontawesome / tabular
        latex_content = f"""\\documentclass[border=2pt]{{standalone}}
\\usepackage[utf8]{{vietnam}}
\\usepackage{{amsmath,amssymb,yhmath,mathrsfs,fontawesome}}
\\usepackage{{array,booktabs,multirow,tabularx}}
\\usepackage{{circuitikz}}
\\usepackage{{pgfplots}}
\\pgfplotsset{{compat=1.18}}
\\usepackage{{tikz}}
\\usepackage{{tkz-tab}}
\\usepackage{{tkz-euclide}}
\\usepackage{{tikz-3dplot}}
\\usetikzlibrary{{shapes.geometric,arrows,calc,intersections,angles,quotes,patterns,snakes,positioning,shapes.misc,decorations.text}}
\\begin{{document}}
{tikz_code}
\\end{{document}}
"""
        with tempfile.TemporaryDirectory() as tmpdir:
            tex_file = os.path.join(tmpdir, "figure.tex")
            pdf_file = os.path.join(tmpdir, "figure.pdf")
            log_file = os.path.join(tmpdir, "figure.log")
            
            with open(tex_file, "w", encoding="utf-8") as f:
                f.write(latex_content)
                
            # 1. Chạy pdflatex biên dịch LaTeX sang PDF
            res_pdf = subprocess.run(
                ["pdflatex", "-interaction=nonstopmode", "-file-line-error", "figure.tex"],
                cwd=tmpdir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="ignore"
            )
            
            if res_pdf.returncode != 0:
                print(f"❌ Lỗi pdflatex khi biên dịch khối TikZ:")
                if os.path.exists(log_file):
                    with open(log_file, "r", encoding="utf-8", errors="ignore") as lf:
                        lines = lf.readlines()
                        err_lines = [line.strip() for line in lines if line.startswith("!")]
                        print("   🔍 Chi tiết lỗi LaTeX:", " | ".join(err_lines[:5]))
                return False
            
            # 2. Chuyển đổi từ PDF sang SVG bằng pdf2svg
            res_svg = subprocess.run(
                ["pdf2svg", pdf_file, svg_path],
                cwd=tmpdir,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            
            if res_svg.returncode != 0:
                print(f"❌ Lỗi pdf2svg: {res_svg.stderr}")
                return False

        print(f"✅ Đã tạo thành công file SVG: {svg_filename} tại thư mục images/")
        return True
        
    except Exception as e:
        print(f"⚠️ Lỗi xử lý TikZ: {str(e)}")
        return False

def process_tikz_from_sheet():
    print("🚀 Bắt đầu đọc Cột J (MaTikz) từ Google Sheet để xuất hình SVG...")
    
    sa_key_json = os.environ.get("GCP_SA_KEY")
    if not sa_key_json:
        raise ValueError("❌ Không tìm thấy biến môi trường GCP_SA_KEY!")

    service_account_info = json.loads(sa_key_json)
    scopes = ["https://www.googleapis.com/auth/spreadsheets.readonly"]
    credentials = Credentials.from_service_account_info(service_account_info, scopes=scopes)
    gc = gspread.authorize(credentials)

    sh = gc.open_by_key(SPREADSHEET_KEY)
    worksheet = sh.worksheet("NganHangCauHoi")
    print(f"📂 Đã mở Sheet: {worksheet.title}")

    rows = worksheet.get_all_values()
    print(f"📊 Tổng số dòng đọc được từ Google Sheet: {len(rows)}")
    
    if len(rows) <= 1:
        print("⚠️ Sheet hiện không có dữ liệu câu hỏi nào.")
        return

    # In ra dòng dữ liệu mẫu đầu tiên (dòng 2) để kiểm tra cấu trúc cột
    if len(rows) > 1:
        sample_row = rows[1]
        print(f"🔍 [DEBUG MẪU] Kiểm tra dòng 2 (Tổng số cột = {len(sample_row)}):")
        print(f"   - Cột J (Index 9 - MaTikz): '{sample_row[9] if len(sample_row) > 9 else 'Không đủ 10 cột'}'")

    compiled_count = 0
    for row_idx in range(1, len(rows)):
        row = rows[row_idx]
        row_num = row_idx + 1
        
        if len(row) <= 9:
            continue
            
        ma_tikz_val = row[9] # Cột J
        
        if ma_tikz_val.strip():
            print(f"📋 [Dòng {row_num}] Dữ liệu nhận từ Cột J: {repr(ma_tikz_val[:80])}")

        if ma_tikz_val and ("\\begin{tikzpicture}" in ma_tikz_val or "\\begin{tikpicture}" in ma_tikz_val or "\\begin{tabular" in ma_tikz_val):
            print(f"⚙️ Phát hiện mã TikZ/tabular hợp lệ tại dòng {row_num}. Đang tiến hành biên dịch...")
            if compile_tikz_to_svg(ma_tikz_val):
                compiled_count += 1
        elif ma_tikz_val.strip():
            print(f"⚠️ [Cảnh báo Dòng {row_num}] Cột J có chữ nhưng KHÔNG chứa '\\begin{{tikzpicture}}' hoặc '\\begin{{tabular}}'.")

    print(f"🎉 Hoàn thành! Đã sinh ra tổng cộng {compiled_count} file hình SVG sẵn sàng để Git Commit.")

if __name__ == "__main__":
    try:
        process_tikz_from_sheet()
    except Exception as e:
        print(f"🔥 LỖI THỰC THI SCRIPT: {str(e)}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
