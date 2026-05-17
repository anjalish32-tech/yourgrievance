from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from config import Config
from models import db, User, Student, Faculty, Grievance, GrievanceResponse, GrievanceEscalation, CourseSpecialization, CoordinatorAssignment
from datetime import datetime

app = Flask(__name__)
app.config.from_object(Config)

# Initialize extensions
db.init_app(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Please log in to access this page.'

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


@app.route('/')
def index():
    if current_user.is_authenticated:
        if current_user.role == 'student':
            return redirect(url_for('student_dashboard'))
        else:
            return redirect(url_for('faculty_dashboard'))
    return render_template('index.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        role = request.form.get('role')
        
        if not email or not password or not role:
            flash('Please fill all fields', 'danger')
            return redirect(url_for('login'))
        
        user = User.query.filter_by(email=email, role=role).first()
        
        if user and user.check_password(password):
            login_user(user)
            flash(f'Welcome {email}!', 'success')
            if user.role == 'student':
                return redirect(url_for('student_dashboard'))
            else:
                return redirect(url_for('faculty_dashboard'))
        else:
            flash('Invalid email or password', 'danger')
    
    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


@app.route('/api/get-specializations', methods=['GET'])
def get_specializations():
    """API endpoint to get specializations for a course"""
    course = request.args.get('course')
    
    if not course:
        return jsonify([])
    
    specs = db.session.query(CourseSpecialization.specialization).filter_by(course=course).distinct().all()
    return jsonify([s[0] for s in specs])


@app.route('/api/get-tracks', methods=['GET'])
def get_tracks():
    """API endpoint to get tracks for a specialization"""
    course = request.args.get('course')
    specialization = request.args.get('specialization')
    
    if not course or not specialization:
        return jsonify([])
    
    tracks = db.session.query(CourseSpecialization.track).filter_by(
        course=course, 
        specialization=specialization
    ).distinct().all()
    return jsonify([t[0] for t in tracks])


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        confirm_password = request.form.get('confirm_password')
        role = request.form.get('role')
        
        if not all([email, password, confirm_password, role]):
            flash('Please fill all fields', 'danger')
            return redirect(url_for('register'))
        
        if password != confirm_password:
            flash('Passwords do not match', 'danger')
            return redirect(url_for('register'))
        
        if User.query.filter_by(email=email).first():
            flash('Email already registered', 'danger')
            return redirect(url_for('register'))
        
        if role == 'student':
            student_id = request.form.get('student_id')
            name = request.form.get('name')
            department = request.form.get('department')
            course = request.form.get('course')
            specialization = request.form.get('course_specialization')
            track = request.form.get('track')
            group = request.form.get('group')
            semester = request.form.get('semester')
            
            # Combine specialization and track
            course_specialization = f"{specialization}-{track}" if track else specialization
            
            if not all([student_id, name, department, course, specialization, group, semester]):
                flash('Please fill all student details', 'danger')
                return redirect(url_for('register'))
            
            user = Student(
                email=email,
                student_id=student_id,
                name=name,
                department=department,
                course=course,
                course_specialization=course_specialization,
                group=group,
                semester=int(semester)
            )
        else:  # faculty
            employee_id = request.form.get('employee_id')
            name = request.form.get('name')
            department = request.form.get('department')
            designation = request.form.get('designation')
            
            if not all([employee_id, name, department, designation]):
                flash('Please fill all faculty details', 'danger')
                return redirect(url_for('register'))
            
            user = Faculty(
                email=email,
                employee_id=employee_id,
                name=name,
                department=department,
                designation=designation
            )
        
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        
        flash('Registration successful! Please log in.', 'success')
        return redirect(url_for('login'))
    
    return render_template('register.html')


@app.route('/student/dashboard')
@login_required
def student_dashboard():
    if current_user.role != 'student':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    student = Student.query.get(current_user.id)
    grievances = student.grievances
    
    # Statistics
    stats = {
        'total': len(grievances),
        'pending': len([g for g in grievances if g.status == 'pending']),
        'assigned': len([g for g in grievances if g.status == 'assigned']),
        'resolved': len([g for g in grievances if g.status == 'resolved']),
        'forwarded': len([g for g in grievances if g.status == 'forwarded'])
    }
    
    return render_template('student_dashboard.html', student=student, grievances=grievances, stats=stats)


@app.route('/student/file-grievance', methods=['GET', 'POST'])
@login_required
def file_grievance():
    if current_user.role != 'student':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        student = Student.query.get(current_user.id)
        
        title = request.form.get('title')
        description = request.form.get('description')
        category = request.form.get('category')
        priority = request.form.get('priority', 'medium')
        
        if not all([title, description, category]):
            flash('Please fill all required fields', 'danger')
            return redirect(url_for('file_grievance'))
        
        # Auto-assign to coordinator based on course specialization and group
        assigned_faculty = None
        course_spec = CourseSpecialization.query.filter_by(
            course=student.course,
            specialization=student.course_specialization.split('-')[0],
            track=student.course_specialization.split('-')[1] if '-' in student.course_specialization else student.course_specialization
        ).first()
        
        if course_spec:
            coordinator_assignment = CoordinatorAssignment.query.filter_by(
                course_specialization_id=course_spec.id,
                group=student.group
            ).first()
            if coordinator_assignment:
                assigned_faculty = coordinator_assignment.faculty_id
        
        grievance = Grievance(
            student_id=current_user.id,
            faculty_id=assigned_faculty,
            title=title,
            description=description,
            category=category,
            department=student.department,
            priority=priority,
            status='assigned' if assigned_faculty else 'pending'
        )
        
        db.session.add(grievance)
        db.session.commit()
        
        flash('Grievance filed successfully!', 'success')
        return redirect(url_for('student_dashboard'))
    
    student = Student.query.get(current_user.id)
    
    # Get assigned coordinator name for display
    assigned_coordinator_name = None
    if student.course_specialization and student.group:
        try:
            course_spec = CourseSpecialization.query.filter_by(
                course=student.course,
                specialization=student.course_specialization.split('-')[0],
                track=student.course_specialization.split('-')[1] if '-' in student.course_specialization else student.course_specialization
            ).first()
            
            if course_spec:
                coordinator_assignment = CoordinatorAssignment.query.filter_by(
                    course_specialization_id=course_spec.id,
                    group=student.group
                ).first()
                if coordinator_assignment and coordinator_assignment.faculty:
                    assigned_coordinator_name = coordinator_assignment.faculty.name
        except:
            pass
    
    student.assigned_coordinator_name = assigned_coordinator_name
    return render_template('file_grievance.html', student=student)


@app.route('/student/grievance/<int:grievance_id>')
@login_required
def view_grievance_student(grievance_id):
    if current_user.role != 'student':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    grievance = Grievance.query.get_or_404(grievance_id)
    
    if grievance.student_id != current_user.id:
        flash('Access denied', 'danger')
        return redirect(url_for('student_dashboard'))
    
    return render_template('view_grievance_student.html', grievance=grievance)


@app.route('/student/grievance/<int:grievance_id>/delete', methods=['POST'])
@login_required
def delete_grievance(grievance_id):
    if current_user.role != 'student':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    grievance = Grievance.query.get_or_404(grievance_id)
    
    if grievance.student_id != current_user.id:
        flash('Access denied', 'danger')
        return redirect(url_for('student_dashboard'))
    
    if grievance.status != 'pending':
        flash('Cannot delete grievance that has been assigned or processed', 'danger')
        return redirect(url_for('student_dashboard'))
    
    db.session.delete(grievance)
    db.session.commit()
    
    flash('Grievance deleted successfully', 'success')
    return redirect(url_for('student_dashboard'))


@app.route('/faculty/dashboard')
@login_required
def faculty_dashboard():
    if current_user.role != 'faculty':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    faculty = Faculty.query.get(current_user.id)
    
    # Get grievances assigned to this faculty
    assigned_grievances = Grievance.query.filter_by(faculty_id=current_user.id).all()
    pending_grievances = [g for g in assigned_grievances if g.status in ['pending', 'assigned']]
    resolved_grievances = [g for g in assigned_grievances if g.status == 'resolved']
    forwarded_grievances = [g for g in assigned_grievances if g.status == 'forwarded']
    
    stats = {
        'total': len(assigned_grievances),
        'pending': len(pending_grievances),
        'resolved': len(resolved_grievances),
        'forwarded': len(forwarded_grievances)
    }
    
    return render_template('faculty_dashboard.html', 
                         faculty=faculty,
                         grievances=assigned_grievances,
                         pending_grievances=pending_grievances,
                         stats=stats)


@app.route('/faculty/grievances')
@login_required
def faculty_grievances():
    if current_user.role != 'faculty':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    faculty = Faculty.query.get(current_user.id)
    
    # Get pending grievances that need assignment
    unassigned_grievances = Grievance.query.filter_by(faculty_id=None, status='pending').all()
    
    # Filter by department
    unassigned_grievances = [g for g in unassigned_grievances if g.department == faculty.department]
    
    return render_template('faculty_grievances.html', grievances=unassigned_grievances)


@app.route('/faculty/grievance/<int:grievance_id>/assign', methods=['POST'])
@login_required
def assign_grievance(grievance_id):
    if current_user.role != 'faculty':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    grievance = Grievance.query.get_or_404(grievance_id)
    grievance.faculty_id = current_user.id
    grievance.status = 'assigned'
    grievance.updated_at = datetime.utcnow()
    
    db.session.commit()
    flash('Grievance assigned to you', 'success')
    return redirect(url_for('view_grievance_faculty', grievance_id=grievance_id))


@app.route('/faculty/grievance/<int:grievance_id>')
@login_required
def view_grievance_faculty(grievance_id):
    if current_user.role != 'faculty':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    grievance = Grievance.query.get_or_404(grievance_id)
    
    if grievance.faculty_id != current_user.id:
        flash('Access denied', 'danger')
        return redirect(url_for('faculty_dashboard'))
    
    return render_template('view_grievance_faculty.html', grievance=grievance)


@app.route('/faculty/grievance/<int:grievance_id>/respond', methods=['POST'])
@login_required
def respond_to_grievance(grievance_id):
    if current_user.role != 'faculty':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    grievance = Grievance.query.get_or_404(grievance_id)
    
    if grievance.faculty_id != current_user.id:
        flash('Access denied', 'danger')
        return redirect(url_for('faculty_dashboard'))
    
    message = request.form.get('message')
    action = request.form.get('action')  # resolve, pending, forward
    
    if not message:
        flash('Please provide a response message', 'danger')
        return redirect(url_for('view_grievance_faculty', grievance_id=grievance_id))
    
    # Create response
    response = GrievanceResponse(
        grievance_id=grievance_id,
        faculty_id=current_user.id,
        message=message,
        status_update=action
    )
    
    db.session.add(response)
    
    # Update grievance status
    if action == 'resolve':
        grievance.status = 'resolved'
        grievance.resolved_at = datetime.utcnow()
    elif action == 'forward':
        grievance.status = 'forwarded'
    else:
        grievance.status = 'pending'
    
    grievance.updated_at = datetime.utcnow()
    db.session.commit()
    
    flash(f'Grievance {action}d successfully!', 'success')
    return redirect(url_for('view_grievance_faculty', grievance_id=grievance_id))


@app.route('/faculty/grievance/<int:grievance_id>/escalate', methods=['POST'])
@login_required
def escalate_grievance(grievance_id):
    if current_user.role != 'faculty':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    grievance = Grievance.query.get_or_404(grievance_id)
    
    if grievance.faculty_id != current_user.id:
        flash('Access denied', 'danger')
        return redirect(url_for('faculty_dashboard'))
    
    reason = request.form.get('reason')
    
    if not reason:
        flash('Please provide a reason for escalation', 'danger')
        return redirect(url_for('view_grievance_faculty', grievance_id=grievance_id))
    
    # Create escalation
    escalation = GrievanceEscalation(
        grievance_id=grievance_id,
        faculty_id=current_user.id,
        reason=reason
    )
    
    # Update grievance status
    grievance.status = 'forwarded'
    grievance.updated_at = datetime.utcnow()
    
    db.session.add(escalation)
    db.session.commit()
    
    flash('Grievance escalated to HOD!', 'success')
    return redirect(url_for('view_grievance_faculty', grievance_id=grievance_id))


@app.route('/hod/dashboard')
@login_required
def hod_dashboard():
    if current_user.role != 'faculty':
        flash('Access denied', 'danger')
        return redirect(url_for('index'))
    
    faculty = Faculty.query.get(current_user.id)
    
    if faculty.designation.lower() != 'hod':
        flash('Access denied - HOD only', 'danger')
        return redirect(url_for('index'))
    
    # Get escalated grievances for this department
    escalated_grievances = GrievanceEscalation.query.filter_by(forwarded_to_id=None).all()
    escalated_grievances = [e.grievance for e in escalated_grievances if e.grievance.department == faculty.department]
    
    return render_template('hod_dashboard.html', faculty=faculty, grievances=escalated_grievances)


@app.errorhandler(404)
def not_found(error):
    return render_template('404.html'), 404


@app.errorhandler(500)
def server_error(error):
    return render_template('500.html'), 500


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)