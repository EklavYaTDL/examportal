from flask import Flask, render_template, request, redirect, url_for, session, flash, send_file, send_from_directory, abort
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
from datetime import datetime, timedelta
from fpdf import FPDF
import fitz # PyMuPDF
from PIL import Image # Pillow

UPLOAD_FOLDER ='mysite/static/uploads'
app = Flask(__name__)
app.secret_key = "eklavya_secret_key"

# ================== Paths & Upload Config ==================
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
QUESTIONS_DIR = os.path.join(STATIC_DIR, "questions")
IMAGES_DIR = os.path.join(STATIC_DIR, "images")
RESULTS_PDF_DIR = os.path.join(STATIC_DIR, "results_pdfs")
EXAM_CONTENT_PDF_DIR = os.path.join(STATIC_DIR, "exam_content_pdfs") # Used for uploaded question paper PDFs
SOLVED_PAPERS_DIR = os.path.join(STATIC_DIR, "student_solved_papers")

# Ensure necessary directories exist
os.makedirs(QUESTIONS_DIR, exist_ok=True)
os.makedirs(os.path.join(QUESTIONS_DIR, "extracted_from_pdf"), exist_ok=True) # New sub-directory for extracted images
os.makedirs(IMAGES_DIR, exist_ok=True)
os.makedirs(RESULTS_PDF_DIR, exist_ok=True)
os.makedirs(EXAM_CONTENT_PDF_DIR, exist_ok=True)
os.makedirs(SOLVED_PAPERS_DIR, exist_ok=True)

# Placeholder image (put a file at static/images/image_not_found.png)
PLACEHOLDER_IMG = os.path.join(IMAGES_DIR, "image_not_found.png")

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

# Database setup
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///eklavya_iqn.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

# ===== Models =====
class Student(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100))
    father_name = db.Column(db.String(100))
    batch = db.Column(db.String(50))
    gmail = db.Column(db.String(100), unique=True)
    password = db.Column(db.String(200))
    exam_allowed = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)

class Exam(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True)
    date_time = db.Column(db.DateTime)
    duration_minutes = db.Column(db.Integer, default=60)
    negative_marking_per_wrong = db.Column(db.Float, default=0.0)
    marks_per_question = db.Column(db.Float, default=1.0)
    is_active = db.Column(db.Boolean, default=True)
    questions = db.relationship('Question', backref='exam', lazy=True, cascade="all, delete-orphan")

class Question(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('exam.id'))
    section = db.Column(db.String(50))
    photo = db.Column(db.String(200))  # store relative path like "GK_GS/123.png" or "extracted_from_pdf/123.png"
    option1 = db.Column(db.String(100))
    option2 = db.Column(db.String(100))
    option3 = db.Column(db.String(100))
    option4 = db.Column(db.String(100))
    answer = db.Column(db.String(10))  # A, B, C, D

class Result(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    student_id = db.Column(db.Integer, db.ForeignKey('student.id'))
    exam_id = db.Column(db.Integer, db.ForeignKey('exam.id'))
    score = db.Column(db.Float)
    total_marks = db.Column(db.Float)
    date_taken = db.Column(db.DateTime, default=datetime.utcnow)
    student_answers_pdf = db.Column(db.String(255))

# NEW MODEL: To track uploaded question paper PDFs
class QuestionPaperPDF(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    exam_id = db.Column(db.Integer, db.ForeignKey('exam.id'))
    filename = db.Column(db.String(255), unique=True) # Path to the uploaded PDF
    upload_date = db.Column(db.DateTime, default=datetime.utcnow)
    exam = db.relationship('Exam', backref='question_pdfs', lazy=True)


# ===== Admin Credentials =====
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin123"

# ===== Helper for logo/bg =====
def get_logo_bg():
    logo_path = os.path.join(IMAGES_DIR, 'logo.png')
    bg_path = os.path.join(IMAGES_DIR, 'background.png')
    logo = url_for('static', filename='images/logo.png') if os.path.exists(logo_path) else ''
    bg = url_for('static', filename='images/background.png') if os.path.exists(bg_path) else ''
    return logo, bg

# ================== Image Safe Serving Route ==================
@app.route("/qimg/<path:relpath>")
def qimg(relpath):
    """
    Serve images from static/questions safely.
    If file is missing, serve a placeholder if available, else 404.
    """
    # prevent path traversal
    relpath = relpath.replace("..", "").lstrip("/\\")
    abs_path = os.path.join(QUESTIONS_DIR, relpath)
    if os.path.exists(abs_path):
        # Serve from the correct subdirectory
        directory = os.path.dirname(relpath)
        filename = os.path.basename(relpath)
        return send_from_directory(os.path.join(QUESTIONS_DIR, directory), filename)
    # fallback to placeholder
    if os.path.exists(PLACEHOLDER_IMG):
        return send_file(PLACEHOLDER_IMG)
    abort(404)

# ===== Routes =====
@app.route('/', methods=['GET','POST'])
def index():
    logo, bg = get_logo_bg()
    if request.method=='POST':
        gmail = request.form['gmail']
        password = request.form['password']
        student = Student.query.filter_by(gmail=gmail).first()
        if student and check_password_hash(student.password, password):
            if student.is_active:
                if student.exam_allowed:
                    session['student_id'] = student.id
                    return redirect(url_for('student_dashboard'))
                else:
                    flash("Admin ने अभी तक आपको exam देने की अनुमति नहीं दी है।")
            else:
                flash("आपका अकाउंट निष्क्रिय कर दिया गया है। कृपया एडमिन से संपर्क करें।")
        else:
            flash("Invalid Gmail or Password")
    return render_template('index.html', logo=logo, background=bg)

@app.route('/register', methods=['GET','POST'])
def register():
    logo, bg = get_logo_bg()
    if request.method=='POST':
        name = request.form['name']
        father = request.form['father']
        batch = request.form['batch']
        gmail = request.form['gmail']
        password = request.form['password']
        if Student.query.filter_by(gmail=gmail).first():
            flash("Gmail पहले से पंजीकृत है।")
        else:
            hashed = generate_password_hash(password)
            new_student = Student(name=name, father_name=father, batch=batch, gmail=gmail, password=hashed)
            db.session.add(new_student)
            db.session.commit()
            flash("सफलतापूर्वक पंजीकृत किया गया। अब आप लॉगिन कर सकते हैं।")
            return redirect(url_for('index'))
    return render_template('register.html', logo=logo, background=bg)

# ===== Student Dashboard =====
@app.route('/student_dashboard')
def student_dashboard():
    logo, bg = get_logo_bg()
    student_id = session.get('student_id')
    if not student_id:
        return redirect(url_for('index'))
    
    student = Student.query.get(student_id)
    if not student or not student.is_active:
        flash("आपका अकाउंट निष्क्रिय कर दिया गया है। कृपया एडमिन से संपर्क करें।")
        session.pop('student_id', None)
        return redirect(url_for('index'))

    taken_exam_ids = [r.exam_id for r in Result.query.filter_by(student_id=student_id).all()]
    exams = Exam.query.filter(Exam.is_active == True, Exam.id.notin_(taken_exam_ids)).all()
    past_results = db.session.query(Result, Exam).join(Exam).filter(Result.student_id == student_id).all()

    return render_template('student_dashboard.html', student=student, exams=exams, past_results=past_results, logo=logo, background=bg)

@app.route('/exam/<int:exam_id>', methods=['GET','POST'])
def exam(exam_id):
    logo, bg = get_logo_bg()
    student_id = session.get('student_id')
    if not student_id:
        return redirect(url_for('index'))

    exam_obj = Exam.query.get(exam_id)
    if not exam_obj or not exam_obj.is_active:
        flash("यह परीक्षा उपलब्ध नहीं है या निष्क्रिय कर दी गई है।")
        return redirect(url_for('student_dashboard'))

    if Result.query.filter_by(student_id=student_id, exam_id=exam_id).first():
        flash("आप यह परीक्षा पहले ही दे चुके हैं।")
        return redirect(url_for('student_dashboard'))

    questions = Question.query.filter_by(exam_id=exam_id).all()
    total_questions = len(questions)
    total_possible_marks = total_questions * exam_obj.marks_per_question

    if request.method=='POST':
        score = 0.0
        student_answers = {}

        # NEW: stats
        attempted = 0
        correct = 0
        wrong = 0
        unattempted = 0
        negative = 0.0

        for q in questions:
            ans = request.form.get(f'q{q.id}')
            student_answers[q.id] = ans if ans else "Not Answered"
            if not ans:
                unattempted += 1
            else:
                attempted += 1
                if ans == q.answer:
                    correct += 1
                    score += float(exam_obj.marks_per_question)
                else:
                    wrong += 1
                    score -= float(exam_obj.negative_marking_per_wrong)
                    negative += float(exam_obj.negative_marking_per_wrong)

        score = max(score, 0.0)
        obtained = score  # alias

        # generate student solved PDF (with summary stats)
        summary_stats = {
            "total": total_questions,
            "attempted": attempted,
            "unattempted": unattempted,
            "correct": correct,
            "wrong": wrong,
            "negative": negative,
            "obtained": obtained,
            "total_marks": total_possible_marks
        }
        student_answers_pdf_path = generate_student_solved_pdf(
            student_id, exam_obj, questions, student_answers, summary_stats
        )

        result = Result(
            student_id=student_id,
            exam_id=exam_id,
            score=score,
            total_marks=total_possible_marks,
            student_answers_pdf=student_answers_pdf_path
        )
        db.session.add(result)
        db.session.commit()

        # regenerate master exam result PDF (admin download)
        generate_exam_result_pdf(exam_id)

        flash(
            f"परीक्षा सबमिट ✅ | Total: {total_questions} | Attempted: {attempted} | "
            f"Unattempted: {unattempted} | Correct: {correct} | Wrong: {wrong} | "
            f"Negative: {negative:.2f} | Score: {score:.2f}/{total_possible_marks}",
        )
        # जैसा आपके कोड में है — submit के बाद student session हटाते हैं
        session.pop('student_id', None)
        return redirect(url_for('index'))

    return render_template('student_exam.html',
                           questions=questions,
                           exam=exam_obj,
                           logo=logo,
                           background=bg,
                           duration_minutes=exam_obj.duration_minutes)

@app.route('/download_student_solved_pdf/<path:filename>')
def download_student_solved_pdf(filename):
    student_id = session.get('student_id')
    if not student_id:
        flash("आपको इस फ़ाइल को डाउनलोड करने की अनुमति नहीं है।")
        return redirect(url_for('index'))
    file_path = os.path.join(SOLVED_PAPERS_DIR, filename)
    if os.path.exists(file_path):
        return send_file(file_path, as_attachment=True)
    else:
        flash("फ़ाइल नहीं मिली।")
        return redirect(url_for('student_dashboard'))

# ===== Admin Login =====
@app.route('/admin', methods=['GET','POST'])
def admin_login():
    logo, bg = get_logo_bg()
    if request.method=='POST':
        username = request.form['username']
        password = request.form['password']
        if username==ADMIN_USERNAME and password==ADMIN_PASSWORD:
            session['admin'] = True
            return redirect(url_for('admin_panel'))
        else:
            flash("अमान्य क्रेडेंशियल।")
    return render_template('admin_login.html', logo=logo, background=bg)

# ===== Admin Panel =====
@app.route('/admin_panel')
def admin_panel():
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    logo, bg = get_logo_bg()
    students = Student.query.all()
    exams = Exam.query.all()
    results = db.session.query(Result, Student, Exam).join(Student).join(Exam).all()
    return render_template('admin_panel.html', students=students, exams=exams, results=results, logo=logo, background=bg)

@app.route('/generate_exam_content_pdf/<int:exam_id>')
def generate_exam_content_pdf_route(exam_id):
    if not session.get('admin'):
        flash("सिर्फ़ एडमिन को इसकी अनुमति है।")
        return redirect(url_for('admin_login'))
    pdf_path = generate_exam_content_pdf(exam_id)
    if os.path.exists(pdf_path):
        return send_file(pdf_path, as_attachment=True)
    else:
        flash("PDF फ़ाइल नहीं बन पाई या नहीं मिली।")
        return redirect(url_for('admin_panel'))

# ===== Upload Logo & Background =====
@app.route('/upload_logo_bg', methods=['POST'])
def upload_logo_bg():
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    logo_file = request.files.get('logo')
    bg_file = request.files.get('background')
    if logo_file and logo_file.filename != '':
        logo_path = os.path.join(IMAGES_DIR, 'logo.png')
        logo_file.save(logo_path)
    if bg_file and bg_file.filename != '':
        bg_path = os.path.join(IMAGES_DIR, 'background.png')
        bg_file.save(bg_path)
    flash("लोगो और बैकग्राउंड सफलतापूर्वक अपडेट किए गए।")
    return redirect(url_for('admin_panel'))

# ===== Allow/Deactivate Students =====
@app.route('/toggle_student_exam_allow/<int:student_id>')
def toggle_student_exam_allow(student_id):
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    student = Student.query.get(student_id)
    if student:
        student.exam_allowed = not student.exam_allowed
        db.session.commit()
        flash(f"छात्र {student.name} की परीक्षा अनुमति {'सक्षम' if student.exam_allowed else 'अक्षम'} की गई।")
    return redirect(url_for('admin_panel'))

@app.route('/toggle_student_active/<int:student_id>')
def toggle_student_active(student_id):
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    student = Student.query.get(student_id)
    if student:
        student.is_active = not student.is_active
        db.session.commit()
        flash(f"छात्र {student.name} का अकाउंट {'सक्रिय' if student.is_active else 'निष्क्रिय'} किया गया।")
    return redirect(url_for('admin_panel'))

@app.route('/allow_multiple_students', methods=['POST'])
def allow_multiple_students():
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    selected_students = request.form.getlist('selected_students')
    action = request.form.get('action')
    if not selected_students:
        flash("कृपया कम से कम एक छात्र का चयन करें।")
        return redirect(url_for('admin_panel'))
    for student_id in selected_students:
        student = Student.query.get(int(student_id))
        if student:
            if action == 'allow_exam':
                student.exam_allowed = True
            elif action == 'disallow_exam':
                student.exam_allowed = False
            elif action == 'activate_account':
                student.is_active = True
            elif action == 'deactivate_account':
                student.is_active = False
            db.session.add(student)
    db.session.commit()
    flash("चयनित छात्रों पर कार्रवाई सफलतापूर्वक की गई।")
    return redirect(url_for('admin_panel'))

# ===== Add Exam =====
@app.route('/add_exam', methods=['GET','POST'])
def add_exam():
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    logo, bg = get_logo_bg() # Added for template
    if request.method=='POST':
        name = request.form['name']
        date_time_str = request.form['date_time']
        duration = int(request.form['duration_minutes'])
        negative_marking = float(request.form['negative_marking_per_wrong'])
        marks_per_question = float(request.form['marks_per_question'])
        date_time = datetime.strptime(date_time_str, "%Y-%m-%dT%H:%M")
        if Exam.query.filter_by(name=name).first():
            flash("इस नाम से एक परीक्षा पहले से मौजूद है।")
            return render_template('add_exam.html', logo=logo, background=bg) # Pass logo/bg
        new_exam = Exam(name=name, date_time=date_time, duration_minutes=duration,
                        negative_marking_per_wrong=negative_marking,
                        marks_per_question=marks_per_question)
        db.session.add(new_exam)
        db.session.commit()
        flash("परीक्षा सफलतापूर्वक जोड़ी गई।")
        return redirect(url_for('admin_panel'))
    return render_template('add_exam.html', logo=logo, background=bg) # Pass logo/bg

# ===== Edit Exam =====
@app.route('/edit_exam/<int:exam_id>', methods=['GET', 'POST'])
def edit_exam(exam_id):
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    logo, bg = get_logo_bg() # Added for template
    exam_to_edit = Exam.query.get_or_404(exam_id)
    if request.method == 'POST':
        exam_to_edit.name = request.form['name']
        exam_to_edit.date_time = datetime.strptime(request.form['date_time'], "%Y-%m-%dT%H:%M")
        exam_to_edit.duration_minutes = int(request.form['duration_minutes'])
        exam_to_edit.negative_marking_per_wrong = float(request.form['negative_marking_per_wrong'])
        exam_to_edit.marks_per_question = float(request.form['marks_per_question'])
        db.session.commit()
        flash("परीक्षा सफलतापूर्वक अपडेट की गई।")
        return redirect(url_for('admin_panel'))
    return render_template('edit_exam.html', exam=exam_to_edit, logo=logo, background=bg) # Pass logo/bg

# ===== Delete Exam =====
@app.route('/delete_exam/<int:exam_id>')
def delete_exam(exam_id):
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    exam_to_delete = Exam.query.get(exam_id)
    if exam_to_delete:
        db.session.delete(exam_to_delete)
        db.session.commit()
        flash("परीक्षा और उससे संबंधित सभी प्रश्न सफलतापूर्वक हटा दिए गए।")
    else:
        flash("परीक्षा नहीं मिली।")
    return redirect(url_for('admin_panel'))

# ===== Toggle Exam Active/Deactive =====
@app.route('/toggle_exam_active/<int:exam_id>')
def toggle_exam_active(exam_id):
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    exam = Exam.query.get(exam_id)
    if exam:
        exam.is_active = not exam.is_active
        db.session.commit()
        flash(f"परीक्षा '{exam.name}' को {'सक्रिय' if exam.is_active else 'निष्क्रिय'} किया गया।")
    return redirect(url_for('admin_panel'))

# ===== Add Question (Manual - existing functionality) =====
@app.route('/add_question', methods=['GET','POST'])
def add_question():
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    logo, bg = get_logo_bg() # Added for template
    exams = Exam.query.all()
    sections = ["Maths","Hindi","Reasoning","GK/GS"]

    last_exam_id = session.get('last_exam_id_add_question')
    last_section = session.get('last_section_add_question')

    if request.method=='POST':
        exam_id = int(request.form['exam_id'])
        section = request.form['section']
        photo_file = request.files.get('photo')
        option1 = request.form['option1']
        option2 = request.form['option2']
        option3 = request.form['option3']
        option4 = request.form['option4']
        answer = request.form['answer']

        photo_filename = None
        if photo_file and photo_file.filename != '':
            if not allowed_file(photo_file.filename):
                flash("केवल PNG, JPG, JPEG, GIF, WEBP फाइलें ही अनुमति हैं।")
                return render_template('add_question.html', exams=exams, sections=sections,
                                       last_exam_id=last_exam_id, last_section=last_section, logo=logo, background=bg)

            original_filename = os.path.splitext(secure_filename(photo_file.filename))[0]
            file_extension = os.path.splitext(secure_filename(photo_file.filename))[1].lower()

            safe_section = section.replace('/', '_').replace('\\', '_')
            save_directory = os.path.join(QUESTIONS_DIR, safe_section)
            os.makedirs(save_directory, exist_ok=True)

            unique_name = f"{exam_id}_{safe_section}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}_{original_filename}{file_extension}"
            save_path = os.path.join(save_directory, unique_name)
            photo_file.save(save_path)

            # store relative path like "GK_GS/unique.png"
            photo_filename = os.path.join(safe_section, unique_name)

        q = Question(exam_id=exam_id, section=section, photo=photo_filename,
                     option1=option1, option2=option2, option3=option3, option4=option4, answer=answer)
        db.session.add(q)
        db.session.commit()

        session['last_exam_id_add_question'] = exam_id
        session['last_section_add_question'] = section

        flash("प्रश्न सफलतापूर्वक जोड़ा गया।")
        return redirect(url_for('add_question'))

    return render_template('add_question.html', exams=exams, sections=sections,
                           last_exam_id=last_exam_id, last_section=last_section, logo=logo, background=bg)

# ===== NEW: Upload Question Paper PDF and Extract Questions =====
@app.route('/upload_question_paper_pdf', methods=['GET', 'POST'])
def upload_question_paper_pdf():
    if not session.get('admin'):
        return redirect(url_for('admin_login'))

    logo, bg = get_logo_bg()
    exams = Exam.query.all()

    if request.method == 'POST':
        exam_id = request.form.get('exam_id')
        question_pdf_file = request.files.get('question_pdf')

        if not exam_id or not question_pdf_file or question_pdf_file.filename == '':
            flash("कृपया परीक्षा और PDF फ़ाइल दोनों का चयन करें।")
            return render_template('upload_question_paper_pdf.html', logo=logo, background=bg, exams=exams)

        if question_pdf_file and question_pdf_file.filename.lower().endswith('.pdf'):
            # Save the uploaded PDF
            pdf_unique_filename = f"{exam_id}_question_paper_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.pdf"
            pdf_save_path = os.path.join(EXAM_CONTENT_PDF_DIR, pdf_unique_filename)
            question_pdf_file.save(pdf_save_path)

            # Create a record for the uploaded PDF
            new_pdf_entry = QuestionPaperPDF(exam_id=exam_id, filename=pdf_unique_filename)
            db.session.add(new_pdf_entry)
            db.session.commit() # Commit here to get new_pdf_entry.id

            # --- Core Logic: Extract each page as an image and create questions ---
            try:
                doc = fitz.open(pdf_save_path)
                extracted_count = 0
                
                # Create a specific directory for images extracted from this PDF
                # This helps in organizing images and potentially deleting them if needed
                extracted_images_subdir = os.path.join("extracted_from_pdf", str(new_pdf_entry.id))
                os.makedirs(os.path.join(QUESTIONS_DIR, extracted_images_subdir), exist_ok=True)

                for page_num in range(len(doc)):
                    page = doc.load_page(page_num)
                    # Render at 2x resolution for better quality, adjust as needed
                    pix = page.get_pixmap(matrix=fitz.Matrix(2, 2)) 
                    
                    # Save each page as a PNG image
                    img_unique_filename = f"{exam_id}_q_{page_num+1}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}.png"
                    img_save_path = os.path.join(QUESTIONS_DIR, extracted_images_subdir, img_unique_filename)
                    
                    # Use PIL to save for better control or if fitz.save() has issues with certain formats
                    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
                    img.save(img_save_path)
                    
                    # Store relative path for the database
                    photo_rel_path = os.path.join(extracted_images_subdir, img_unique_filename)
                    
                    # Create a Question entry for each extracted image
                    q = Question(
                        exam_id=exam_id,
                        section="General", # Default section, admin can change later
                        photo=photo_rel_path,
                        option1="A", # Default options
                        option2="B",
                        option3="C",
                        option4="D",
                        answer="A" # Default answer, admin will change
                    )
                    db.session.add(q)
                    extracted_count += 1
                
                db.session.commit()
                flash(f"{extracted_count} प्रश्न PDF से निकाले गए और जोड़े गए। अब उनके विकल्प और उत्तर संपादित करें।")
                return redirect(url_for('edit_questions_from_pdf', exam_id=exam_id))

            except Exception as e:
                db.session.rollback() # Rollback any partial changes
                flash(f"PDF से प्रश्न निकालने में त्रुटि हुई: {e}")
                # Clean up uploaded PDF and any extracted images if extraction fails
                if os.path.exists(pdf_save_path):
                    os.remove(pdf_save_path)
                # Optionally, remove the created extracted_images_subdir if it's empty
                if os.path.exists(os.path.join(QUESTIONS_DIR, extracted_images_subdir)) and not os.listdir(os.path.join(QUESTIONS_DIR, extracted_images_subdir)):
                    os.rmdir(os.path.join(QUESTIONS_DIR, extracted_images_subdir))
                return render_template('upload_question_paper_pdf.html', logo=logo, background=bg, exams=exams)
        else:
            flash("केवल PDF फाइलें ही अनुमति हैं।")
            return render_template('upload_question_paper_pdf.html', logo=logo, background=bg, exams=exams)
    
    return render_template('upload_question_paper_pdf.html', logo=logo, background=bg, exams=exams)

# ===== NEW: Edit Questions (options and answers) after PDF extraction =====
@app.route('/edit_questions_from_pdf/<int:exam_id>', methods=['GET', 'POST'])
def edit_questions_from_pdf(exam_id):
    if not session.get('admin'):
        return redirect(url_for('admin_login'))

    logo, bg = get_logo_bg()
    exam = Exam.query.get_or_404(exam_id)
    # Fetch questions for this exam, ordered by ID to maintain the order they were added
    questions = Question.query.filter_by(exam_id=exam_id).order_by(Question.id).all() 
    sections = ["Maths","Hindi","Reasoning","GK/GS"]

    if request.method == 'POST':
        # Handle updates for all questions on the page
        for q in questions:
            q.section = request.form.get(f'section_{q.id}')
            q.option1 = request.form.get(f'option1_{q.id}')
            q.option2 = request.form.get(f'option2_{q.id}')
            q.option3 = request.form.get(f'option3_{q.id}')
            q.option4 = request.form.get(f'option4_{q.id}')
            q.answer = request.form.get(f'answer_{q.id}')
        
        db.session.commit()
        flash("प्रश्न सफलतापूर्वक अपडेट किए गए।")
        return redirect(url_for('admin_panel')) # Redirect back to admin panel after saving

    return render_template('edit_questions_from_pdf.html', 
                           exam=exam, 
                           questions=questions, 
                           sections=sections, 
                           logo=logo, 
                           background=bg)

# ===== Delete Student =====
@app.route('/delete_student/<int:student_id>')
def delete_student(student_id):
    if not session.get('admin'):
        return redirect(url_for('admin_login'))
    student = Student.query.get(student_id)
    if student:
        Result.query.filter_by(student_id=student_id).delete()
        db.session.delete(student)
        db.session.commit()
        flash("छात्र और उससे संबंधित सभी परिणाम सफलतापूर्वक हटा दिए गए।")
    return redirect(url_for('admin_panel'))

# ===== PDF Functions =====
def generate_exam_content_pdf(exam_id):
    exam = Exam.query.get(exam_id)
    questions = Question.query.filter_by(exam_id=exam_id).all()

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(0, 10, f"Exam: {exam.name}", ln=True, align='C')
    pdf.cell(0, 10, f"Date & Time: {exam.date_time.strftime('%Y-%m-%d %H:%M')}", ln=True, align='C')
    pdf.cell(0, 10, f"Duration: {exam.duration_minutes} minutes", ln=True, align='C')
    pdf.cell(0, 10, f"Marks per Question: {exam.marks_per_question}", ln=True, align='C')
    pdf.cell(0, 10, f"Negative Marking: {exam.negative_marking_per_wrong} per wrong answer", ln=True, align='C')
    pdf.ln(5)

    pdf.set_font("Arial", '', 12)
    for idx, q in enumerate(questions, 1):
        pdf.multi_cell(0, 8, f"Q{idx}. ({q.section}):")
        if q.photo:
            try:
                full_image_path = os.path.join(QUESTIONS_DIR, q.photo)
                if os.path.exists(full_image_path):
                    # Calculate image width to fit page, maintaining aspect ratio
                    img_width = pdf.w - 2 * pdf.l_margin - 20
                    img = Image.open(full_image_path)
                    aspect_ratio = img.height / img.width
                    img_height = img_width * aspect_ratio
                    
                    # Check if image fits on current page, if not, add new page
                    if pdf.get_y() + img_height + 20 > pdf.h - pdf.b_margin: # 20 is buffer
                        pdf.add_page()
                        pdf.set_font("Arial", '', 12) # Reset font after new page
                        pdf.multi_cell(0, 8, f"Q{idx}. ({q.section}): (continued)")

                    pdf.image(full_image_path, w=img_width, h=img_height)
                else:
                    pdf.set_text_color(255, 0, 0)
                    pdf.cell(0, 6, "Image not found!", ln=True)
                    pdf.set_text_color(0, 0, 0)
            except Exception as e:
                pdf.set_text_color(255, 0, 0)
                pdf.cell(0, 6, f"Error loading image: {e}", ln=True)
                pdf.set_text_color(0, 0, 0)
        pdf.cell(0, 6, f"A) {q.option1}", ln=True)
        pdf.cell(0, 6, f"B) {q.option2}", ln=True)
        pdf.cell(0, 6, f"C) {q.option3}", ln=True)
        pdf.cell(0, 6, f"D) {q.option4}", ln=True)
        pdf.cell(0, 6, f"Correct Answer: {q.answer}", ln=True)
        pdf.ln(4)

    pdf_path = os.path.join(EXAM_CONTENT_PDF_DIR, f"exam_content_{exam.id}.pdf")
    pdf.output(pdf_path)
    return pdf_path

def generate_exam_result_pdf(exam_id):
    exam = Exam.query.get(exam_id)
    results = db.session.query(Result, Student).filter(Result.exam_id==exam_id).join(Student).all()

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(0, 10, f"Results for Exam: {exam.name}", ln=True, align='C')
    pdf.ln(5)

    # NEW: include Gmail column
    pdf.set_font("Arial", 'B', 11)
    pdf.cell(35, 10, "Name", 1)
    pdf.cell(40, 10, "Father's Name", 1)
    pdf.cell(35, 10, "Gmail", 1)
    pdf.cell(20, 10, "Batch", 1)
    pdf.cell(22, 10, "Score", 1)
    pdf.cell(28, 10, "Total Marks", 1)
    pdf.cell(30, 10, "Date Taken", 1, ln=True)
    
    pdf.set_font("Arial", '', 9)
    for res, stu in results:
        pdf.cell(35, 8, (stu.name or "")[:18], 1)
        pdf.cell(40, 8, (stu.father_name or "")[:22], 1)
        pdf.cell(35, 8, (stu.gmail or "")[:20], 1)
        pdf.cell(20, 8, (stu.batch or ""), 1)
        pdf.cell(22, 8, f"{res.score:.2f}", 1)
        pdf.cell(28, 8, f"{res.total_marks:.2f}", 1)
        pdf.cell(30, 8, res.date_taken.strftime('%Y-%m-%d %H:%M'), 1, ln=True)

    pdf_path = os.path.join(RESULTS_PDF_DIR, f"results_exam_{exam.id}.pdf")
    pdf.output(pdf_path)
    return pdf_path

def generate_student_solved_pdf(student_id, exam_obj, questions, student_answers, summary_stats=None):
    """
    summary_stats (dict): {
        total, attempted, unattempted, correct, wrong, negative, obtained, total_marks
    }
    """
    student = Student.query.get(student_id)
    if not student:
        return None

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(0, 10, f"Exam: {exam_obj.name} - Solved Paper", ln=True, align='C')
    pdf.cell(0, 10, f"Student: {student.name} ({student.gmail})", ln=True, align='C')
    pdf.cell(0, 10, f"Date Taken: {datetime.utcnow().strftime('%Y-%m-%d %H:%M')}", ln=True, align='C')
    pdf.ln(3)

    # NEW: summary box
    if summary_stats:
        pdf.set_font("Arial", 'B', 12)
        pdf.cell(0, 8, "Summary:", ln=True)
        pdf.set_font("Arial", '', 11)
        pdf.cell(0, 6, f"Total: {summary_stats.get('total')} | Attempted: {summary_stats.get('attempted')} | "
                        f"Unattempted: {summary_stats.get('unattempted')}", ln=True)
        pdf.cell(0, 6, f"Correct: {summary_stats.get('correct')} | Wrong: {summary_stats.get('wrong')} | "
                        f"Negative: {summary_stats.get('negative'): .2f}", ln=True)
        pdf.cell(0, 6, f"Score: {summary_stats.get('obtained'): .2f} / {summary_stats.get('total_marks')}", ln=True)
        pdf.ln(4)

    pdf.set_font("Arial", '', 12)
    for idx, q in enumerate(questions, 1):
        student_ans = student_answers.get(q.id, "Not Answered")
        is_correct = "Correct" if student_ans == q.answer else "Incorrect"
        
        pdf.multi_cell(0, 8, f"Q{idx}. ({q.section}):")
        if q.photo:
            try:
                full_image_path = os.path.join(QUESTIONS_DIR, q.photo)
                if os.path.exists(full_image_path):
                    # Calculate image width to fit page, maintaining aspect ratio
                    img_width = pdf.w - 2 * pdf.l_margin - 20
                    img = Image.open(full_image_path)
                    aspect_ratio = img.height / img.width
                    img_height = img_width * aspect_ratio

                    # Check if image fits on current page, if not, add new page
                    if pdf.get_y() + img_height + 20 > pdf.h - pdf.b_margin: # 20 is buffer
                        pdf.add_page()
                        pdf.set_font("Arial", '', 12) # Reset font after new page
                        pdf.multi_cell(0, 8, f"Q{idx}. ({q.section}): (continued)")

                    pdf.image(full_image_path, w=img_width, h=img_height)
                else:
                    pdf.set_text_color(255, 0, 0)
                    pdf.cell(0, 6, "Image not found!", ln=True)
                    pdf.set_text_color(0, 0, 0)
            except Exception as e:
                pdf.set_text_color(255, 0, 0)
                pdf.cell(0, 6, f"Error loading image: {e}", ln=True)
                pdf.set_text_color(0, 0, 0)

        pdf.cell(0, 6, f"A) {q.option1}", ln=True)
        pdf.cell(0, 6, f"B) {q.option2}", ln=True)
        pdf.cell(0, 6, f"C) {q.option3}", ln=True)
        pdf.cell(0, 6, f"D) {q.option4}", ln=True)
        pdf.set_font("Arial", 'B', 12)
        pdf.cell(0, 6, f"Your Answer: {student_ans} ({is_correct})", ln=True)
        pdf.cell(0, 6, f"Correct Answer: {q.answer}", ln=True)
        pdf.set_font("Arial", '', 12)
        pdf.ln(4)

    filename = f"solved_exam_{exam_obj.id}_student_{student.id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf"
    pdf_path = os.path.join(SOLVED_PAPERS_DIR, filename)
    pdf.output(pdf_path)
    return filename

# ===== Extra: Admin download for master results PDF =====
@app.route("/download_exam_results_pdf/<int:exam_id>")
def download_exam_results_pdf(exam_id):
    if not session.get('admin'):
        flash("सिर्फ़ एडमिन को इसकी अनुमति है।")
        return redirect(url_for('admin_login'))
    pdf_path = os.path.join(RESULTS_PDF_DIR, f"results_exam_{exam_id}.pdf")
    if not os.path.exists(pdf_path):
        # regenerate if missing
        pdf_path = generate_exam_result_pdf(exam_id)
    if os.path.exists(pdf_path):
        return send_file(pdf_path, as_attachment=True)
    flash("PDF उपलब्ध नहीं है।")
    return redirect(url_for('admin_panel'))

# ===== Admin Logout =====
@app.route('/admin_logout')
def admin_logout():
    session.pop('admin', None)
    return redirect(url_for('admin_login'))

# ===== Main =====
if __name__=="__main__":
    with app.app_context():
        db.create_all()
    app.run(host='0.0.0.0', port=5000, debug=False)

