from flask import Flask, render_template, request, redirect, session, flash
from flask_mail import Mail, Message
import sqlite3
import bcrypt
import random
import config
import os
from werkzeug.utils import secure_filename
import razorpay
import traceback
from flask import make_response, render_template
from utils.pdf_generator import generate_pdf
from datetime import datetime

app = Flask(__name__)

# ----------------------------------------------------------------
# SINGLE DATE FILTER (replaces the two broken duplicate ones)
# ----------------------------------------------------------------
@app.template_filter('fdate')
def fdate_filter(value, fmt='%d %b %Y'):
    if not value:
        return '-'
    if isinstance(value, str):
        try:
            value = datetime.strptime(value[:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            return value
    return value.strftime(fmt)

app.secret_key = config.SECRET_KEY

razorpay_client = razorpay.Client(
    auth=(config.RAZORPAY_KEY_ID, config.RAZORPAY_KEY_SECRET)
)

# ---------------- EMAIL CONFIGURATION ----------------
app.config['MAIL_SERVER'] = config.MAIL_SERVER
app.config['MAIL_PORT'] = config.MAIL_PORT
app.config['MAIL_USE_TLS'] = config.MAIL_USE_TLS
app.config['MAIL_USERNAME'] = config.MAIL_USERNAME
app.config['MAIL_PASSWORD'] = config.MAIL_PASSWORD

mail = Mail(app)

# ---------------- UPLOAD FOLDERS ----------------
UPLOAD_FOLDER = 'static/uploads/product_images'
ADMIN_UPLOAD_FOLDER = 'static/uploads/admin_profiles'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['ADMIN_UPLOAD_FOLDER'] = ADMIN_UPLOAD_FOLDER

# Auto-create upload directories
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(ADMIN_UPLOAD_FOLDER, exist_ok=True)

# ---------------- SQLITE DB PATH ----------------
DATABASE = 'smartcart.db'


# ---------------- DB CONNECTION ----------------
def get_db_connection():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row  # Enables dict-like access (row['column'])
    return conn


# ---------------- DB INITIALIZATION ----------------
def init_db():
    """Creates all tables if they don't exist."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.executescript("""
        CREATE TABLE IF NOT EXISTS admin (
            admin_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            profile_image TEXT
        );

        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            phone TEXT,
            address TEXT
        );

        CREATE TABLE IF NOT EXISTS products (
            product_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            category TEXT,
            price REAL NOT NULL,
            image TEXT
        );

        CREATE TABLE IF NOT EXISTS orders (
            order_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            razorpay_order_id TEXT,
            razorpay_payment_id TEXT,
            amount REAL NOT NULL,
            payment_status TEXT DEFAULT 'pending',
            delivery_address TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        );

        CREATE TABLE IF NOT EXISTS order_items (
            item_id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            product_id INTEGER,
            product_name TEXT NOT NULL,
            quantity INTEGER NOT NULL,
            price REAL NOT NULL,
            FOREIGN KEY (order_id) REFERENCES orders(order_id)
        );
    """)

    conn.commit()
    conn.close()


# ================================================================
# ROUTE 0: HOME
# ================================================================
@app.route('/')
def home():
    return redirect('/user-login')

# ================================================================
# ROUTE 1: ADMIN SIGNUP (SEND OTP)
# ================================================================
@app.route('/admin-signup', methods=['GET', 'POST'])
def admin_signup():
    if request.method == "GET":
        return render_template("admin/admin_signup.html")

    name = request.form['name']
    email = request.form['email']

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT admin_id FROM admin WHERE email=?", (email,))
    existing_admin = cursor.fetchone()
    conn.close()

    if existing_admin:
        flash("This email is already registered. Please login instead.", "danger")
        return redirect('/admin-signup')

    session['signup_name'] = name
    session['signup_email'] = email
    otp = random.randint(100000, 999999)
    session['otp'] = otp
    session['otp_purpose'] = 'admin_signup'

    try:
        message = Message(
            subject="SmartCart Admin OTP",
            sender=config.MAIL_USERNAME,
            recipients=[email]
        )
        message.body = f"Your OTP for SmartCart Admin Registration is: {otp}\n\nThis OTP is valid for 10 minutes."
        mail.send(message)
        flash("OTP sent to your email!", "success")
    except Exception as e:
        flash(f"Error sending email: {str(e)}", "danger")

    return redirect('/verify-otp')

# ================================================================
# ROUTE 2: VERIFY OTP PAGE (GET)
# ================================================================
@app.route('/verify-otp', methods=['GET'])
def verify_otp_get():
    return render_template("admin/verify_otp.html")

# ================================================================
# ROUTE 3: VERIFY OTP + SAVE ADMIN (POST)
# ================================================================
@app.route('/verify-otp', methods=['POST'])
def verify_otp_post():
    user_otp = request.form['otp']
    password = request.form['password']

    if str(session.get('otp')) != str(user_otp):
        flash("Invalid OTP. Try again!", "danger")
        return redirect('/verify-otp')

    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO admin (name, email, password) VALUES (?, ?, ?)",
        (session['signup_name'], session['signup_email'], hashed_password)
    )
    conn.commit()
    conn.close()

    session.pop('otp', None)
    session.pop('signup_name', None)
    session.pop('signup_email', None)
    session.pop('otp_purpose', None)

    flash("Admin Registered Successfully! Please login.", "success")
    return redirect('/admin-login')

# ================================================================
# ROUTE 4: ADMIN LOGIN
# ================================================================
@app.route('/admin-login', methods=['GET', 'POST'])
def admin_login():
    if request.method == 'GET':
        return render_template("admin/admin_login.html")

    email = request.form['email']
    password = request.form['password']

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM admin WHERE email=?", (email,))
    admin = cursor.fetchone()
    conn.close()

    if admin is None:
        flash("Email not found! Please register first.", "danger")
        return redirect('/admin-login')

    stored_hashed_password = admin['password']
    if isinstance(stored_hashed_password, str):
        stored_hashed_password = stored_hashed_password.encode('utf-8')

    if not bcrypt.checkpw(password.encode('utf-8'), stored_hashed_password):
        flash("Incorrect password! Try again.", "danger")
        return redirect('/admin-login')

    session['admin_id'] = admin['admin_id']
    session['admin_name'] = admin['name']
    session['admin_email'] = admin['email']

    flash("Login Successful! Welcome back.", "success")
    return redirect('/admin-dashboard')

# ================================================================
# ROUTE 4A: ADMIN FORGOT PASSWORD - SEND OTP
# ================================================================
@app.route('/admin-forgot-password', methods=['GET', 'POST'])
def admin_forgot_password():
    if request.method == 'GET':
        return render_template("admin/admin_forgot_password.html")

    email = request.form['email']

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM admin WHERE email=?", (email,))
    admin = cursor.fetchone()
    conn.close()

    if not admin:
        flash("Email not found! Please check your email.", "danger")
        return redirect('/admin-forgot-password')

    otp = random.randint(100000, 999999)
    session['reset_otp'] = otp
    session['reset_email'] = email
    session['reset_role'] = 'admin'

    try:
        message = Message(
            subject="SmartCart Password Reset OTP",
            sender=config.MAIL_USERNAME,
            recipients=[email]
        )
        message.body = f"Your OTP for SmartCart Admin Password Reset is: {otp}\n\nThis OTP is valid for 10 minutes.\n\nIf you did not request this, please ignore this email."
        mail.send(message)
        flash("OTP sent to your email!", "success")
    except Exception as e:
        flash(f"Error sending email: {str(e)}", "danger")
        return redirect('/admin-forgot-password')

    return redirect('/admin-reset-password')

# ================================================================
# ROUTE 4B: ADMIN RESET PASSWORD - VERIFY OTP & SET NEW PASSWORD
# ================================================================
@app.route('/admin-reset-password', methods=['GET', 'POST'])
def admin_reset_password():
    if request.method == 'GET':
        return render_template("admin/admin_reset_password.html")

    user_otp = request.form['otp']
    new_password = request.form['password']
    confirm_password = request.form['confirm_password']

    if str(session.get('reset_otp')) != str(user_otp):
        flash("Invalid OTP. Please try again.", "danger")
        return redirect('/admin-reset-password')

    if new_password != confirm_password:
        flash("Passwords do not match!", "danger")
        return redirect('/admin-reset-password')

    hashed_password = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt())
    email = session.get('reset_email')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE admin SET password=? WHERE email=?", (hashed_password, email))
    conn.commit()
    conn.close()

    session.pop('reset_otp', None)
    session.pop('reset_email', None)
    session.pop('reset_role', None)

    flash("Password reset successfully! Please login with your new password.", "success")
    return redirect('/admin-login')

# ================================================================
# ROUTE 5: ADMIN DASHBOARD
# ================================================================
@app.route('/admin-dashboard')
def admin_dashboard():
    if 'admin_id' not in session:
        flash("Please login to access dashboard!", "danger")
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) as total_products FROM products")
    total_products = cursor.fetchone()['total_products']

    cursor.execute("SELECT COUNT(*) as total_orders FROM orders")
    total_orders = cursor.fetchone()['total_orders']

    cursor.execute("SELECT COALESCE(SUM(amount), 0) as total_revenue FROM orders WHERE payment_status='paid'")
    total_revenue = cursor.fetchone()['total_revenue']

    cursor.execute("SELECT COUNT(*) as total_users FROM users")
    total_users = cursor.fetchone()['total_users']

    cursor.execute("""
        SELECT o.order_id, o.amount, o.payment_status, o.created_at, u.name as user_name 
        FROM orders o 
        JOIN users u ON o.user_id = u.user_id 
        ORDER BY o.created_at DESC LIMIT 5
    """)
    recent_orders = cursor.fetchall()
    conn.close()

    return render_template("admin/dashboard.html",
                           admin_name=session['admin_name'],
                           total_products=total_products,
                           total_orders=total_orders,
                           total_revenue=total_revenue,
                           total_users=total_users,
                           recent_orders=recent_orders)

# ================================================================
# ROUTE 6: ADMIN LOGOUT
# ================================================================
@app.route('/admin-logout')
def admin_logout():
    session.pop('admin_id', None)
    session.pop('admin_name', None)
    session.pop('admin_email', None)
    flash("Logged out successfully.", "success")
    return redirect('/admin-login')

# ================================================================
# ROUTE 7 & 8: ADD PRODUCT
# ================================================================
@app.route('/admin/add-item', methods=['GET', 'POST'])
def add_item():
    if 'admin_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/admin-login')

    if request.method == 'GET':
        return render_template("admin/add_item.html")

    name = request.form['name']
    description = request.form['description']
    category = request.form['category']
    price = request.form['price']
    image_file = request.files['image']

    if image_file.filename == "":
        flash("Please upload a product image!", "danger")
        return redirect('/admin/add-item')

    filename = secure_filename(image_file.filename)
    image_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    image_file.save(image_path)

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO products (name, description, category, price, image) VALUES (?, ?, ?, ?, ?)",
        (name, description, category, price, filename)
    )
    conn.commit()
    conn.close()

    flash("Product added successfully!", "success")
    return redirect('/admin/add-item')

# ================================================================
# ROUTE 9: DISPLAY ALL PRODUCTS (Admin)
# ================================================================
@app.route('/admin/item-list')
def item_list():
    if 'admin_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/admin-login')

    search = request.args.get('search', '')
    category_filter = request.args.get('category', '')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    query = "SELECT * FROM products WHERE 1=1"
    params = []

    if search:
        query += " AND name LIKE ?"
        params.append("%" + search + "%")

    if category_filter:
        query += " AND category = ?"
        params.append(category_filter)

    query += " ORDER BY product_id DESC"
    cursor.execute(query, params)
    products = cursor.fetchall()
    conn.close()

    return render_template("admin/item_list.html", products=products, categories=categories)

# ================================================================
# ROUTE 10: VIEW SINGLE PRODUCT
# ================================================================
@app.route('/admin/view-item/<int:item_id>')
def view_item(item_id):
    if 'admin_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM products WHERE product_id = ?", (item_id,))
    product = cursor.fetchone()
    conn.close()

    if not product:
        flash("Product not found!", "danger")
        return redirect('/admin/item-list')

    return render_template("admin/view_item.html", product=product)

# ================================================================
# ROUTE 11 & 12: UPDATE PRODUCT
# ================================================================
@app.route('/admin/update-item/<int:item_id>', methods=['GET', 'POST'])
def update_item(item_id):
    if 'admin_id' not in session:
        flash("Please login!", "danger")
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM products WHERE product_id = ?", (item_id,))
    product = cursor.fetchone()

    if not product:
        flash("Product not found!", "danger")
        conn.close()
        return redirect('/admin/item-list')

    if request.method == 'GET':
        conn.close()
        return render_template("admin/update_item.html", product=product)

    name = request.form['name']
    description = request.form['description']
    category = request.form['category']
    price = request.form['price']
    new_image = request.files['image']
    old_image_name = product['image']

    if new_image and new_image.filename != "":
        new_filename = secure_filename(new_image.filename)
        new_image_path = os.path.join(app.config['UPLOAD_FOLDER'], new_filename)
        new_image.save(new_image_path)

        old_image_path = os.path.join(app.config['UPLOAD_FOLDER'], old_image_name)
        if os.path.exists(old_image_path):
            os.remove(old_image_path)

        final_image_name = new_filename
    else:
        final_image_name = old_image_name

    cursor.execute("""
        UPDATE products SET name=?, description=?, category=?, price=?, image=?
        WHERE product_id=?
    """, (name, description, category, price, final_image_name, item_id))
    conn.commit()
    conn.close()

    flash("Product updated successfully!", "success")
    return redirect('/admin/item-list')

# ================================================================
# ROUTE 13: DELETE PRODUCT
# ================================================================
@app.route('/admin/delete-item/<int:item_id>')
def delete_item(item_id):
    if 'admin_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT image FROM products WHERE product_id=?", (item_id,))
    product = cursor.fetchone()

    if not product:
        flash("Product not found!", "danger")
        conn.close()
        return redirect('/admin/item-list')

    image_path = os.path.join(app.config['UPLOAD_FOLDER'], product['image'])
    if os.path.exists(image_path):
        os.remove(image_path)

    cursor.execute("DELETE FROM products WHERE product_id=?", (item_id,))
    conn.commit()
    conn.close()

    flash("Product deleted successfully!", "success")
    return redirect('/admin/item-list')

# ================================================================
# ROUTE 14 & 15: ADMIN PROFILE
# ================================================================
@app.route('/admin/profile', methods=['GET', 'POST'])
def admin_profile():
    if 'admin_id' not in session:
        flash("Please login!", "danger")
        return redirect('/admin-login')

    admin_id = session['admin_id']
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'GET':
        cursor.execute("SELECT * FROM admin WHERE admin_id = ?", (admin_id,))
        admin = cursor.fetchone()
        conn.close()
        return render_template("admin/admin_profile.html", admin=admin)

    name = request.form['name']
    email = request.form['email']
    new_password = request.form['password']
    new_image = request.files['profile_image']

    cursor.execute("SELECT * FROM admin WHERE admin_id = ?", (admin_id,))
    admin = cursor.fetchone()
    old_image_name = admin['profile_image']

    if new_password:
        hashed_password = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt())
    else:
        hashed_password = admin['password']

    if new_image and new_image.filename != "":
        new_filename = secure_filename(new_image.filename)
        image_path = os.path.join(app.config['ADMIN_UPLOAD_FOLDER'], new_filename)
        new_image.save(image_path)

        if old_image_name:
            old_image_path = os.path.join(app.config['ADMIN_UPLOAD_FOLDER'], old_image_name)
            if os.path.exists(old_image_path):
                os.remove(old_image_path)

        final_image_name = new_filename
    else:
        final_image_name = old_image_name

    cursor.execute("""
        UPDATE admin SET name=?, email=?, password=?, profile_image=? WHERE admin_id=?
    """, (name, email, hashed_password, final_image_name, admin_id))
    conn.commit()
    conn.close()

    session['admin_name'] = name
    session['admin_email'] = email

    flash("Profile updated successfully!", "success")
    return redirect('/admin/profile')

# ================================================================
# ROUTE 16: USER REGISTRATION
# ================================================================
@app.route('/user-register', methods=['GET', 'POST'])
def user_register():
    if request.method == 'GET':
        return render_template("user/user_register.html")

    name = request.form['name']
    email = request.form['email']
    password = request.form['password']
    phone = request.form.get('phone', '')
    address = request.form.get('address', '')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE email=?", (email,))
    existing_user = cursor.fetchone()

    if existing_user:
        flash("Email already registered! Please login.", "danger")
        conn.close()
        return redirect('/user-register')

    hashed_password = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
    cursor.execute(
        "INSERT INTO users (name, email, password, phone, address) VALUES (?, ?, ?, ?, ?)",
        (name, email, hashed_password, phone, address)
    )
    conn.commit()
    conn.close()

    flash("Registration successful! Please login.", "success")
    return redirect('/user-login')

# ================================================================
# ROUTE 17: USER LOGIN
# ================================================================
@app.route('/user-login', methods=['GET', 'POST'])
def user_login():
    if request.method == 'GET':
        return render_template("user/user_login.html")

    email = request.form['email']
    password = request.form['password']

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE email=?", (email,))
    user = cursor.fetchone()
    conn.close()

    if not user:
        flash("Email not found! Please register.", "danger")
        return redirect('/user-login')

    stored_pw = user['password']
    if isinstance(stored_pw, str):
        stored_pw = stored_pw.encode('utf-8')

    if not bcrypt.checkpw(password.encode('utf-8'), stored_pw):
        flash("Incorrect password!", "danger")
        return redirect('/user-login')

    session['user_id'] = user['user_id']
    session['user_name'] = user['name']
    session['user_email'] = user['email']

    flash("Login successful!", "success")
    return redirect('/user-dashboard')

# ================================================================
# ROUTE 17A: USER FORGOT PASSWORD - SEND OTP
# ================================================================
@app.route('/user-forgot-password', methods=['GET', 'POST'])
def user_forgot_password():
    if request.method == 'GET':
        return render_template("user/user_forgot_password.html")

    email = request.form['email']

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE email=?", (email,))
    user = cursor.fetchone()
    conn.close()

    if not user:
        flash("Email not found! Please check your email.", "danger")
        return redirect('/user-forgot-password')

    otp = random.randint(100000, 999999)
    session['user_reset_otp'] = otp
    session['user_reset_email'] = email

    try:
        message = Message(
            subject="SmartCart Password Reset OTP",
            sender=config.MAIL_USERNAME,
            recipients=[email]
        )
        message.body = f"Your OTP for SmartCart Password Reset is: {otp}\n\nThis OTP is valid for 10 minutes.\n\nIf you did not request this, please ignore this email."
        mail.send(message)
        flash("OTP sent to your email!", "success")
    except Exception as e:
        flash(f"Error sending email: {str(e)}", "danger")
        return redirect('/user-forgot-password')

    return redirect('/user-reset-password')

# ================================================================
# ROUTE 17B: USER RESET PASSWORD - VERIFY OTP & SET NEW PASSWORD
# ================================================================
@app.route('/user-reset-password', methods=['GET', 'POST'])
def user_reset_password():
    if request.method == 'GET':
        return render_template("user/user_reset_password.html")

    user_otp = request.form['otp']
    new_password = request.form['password']
    confirm_password = request.form['confirm_password']

    if str(session.get('user_reset_otp')) != str(user_otp):
        flash("Invalid OTP. Please try again.", "danger")
        return redirect('/user-reset-password')

    if new_password != confirm_password:
        flash("Passwords do not match!", "danger")
        return redirect('/user-reset-password')

    hashed_password = bcrypt.hashpw(new_password.encode('utf-8'), bcrypt.gensalt())
    email = session.get('user_reset_email')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET password=? WHERE email=?", (hashed_password, email))
    conn.commit()
    conn.close()

    session.pop('user_reset_otp', None)
    session.pop('user_reset_email', None)

    flash("Password reset successfully! Please login.", "success")
    return redirect('/user-login')

# ================================================================
# ROUTE 18: USER DASHBOARD
# ================================================================
@app.route('/user-dashboard')
def user_dashboard():
    if 'user_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/user-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM products ORDER BY product_id DESC LIMIT 8")
    featured_products = cursor.fetchall()
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()
    conn.close()

    cart = session.get('cart', {})
    cart_count = sum(item['quantity'] for item in cart.values())

    return render_template("user/user_home.html",
                           user_name=session['user_name'],
                           featured_products=featured_products,
                           categories=categories,
                           cart_count=cart_count)

# ================================================================
# ROUTE 19: USER LOGOUT
# ================================================================
@app.route('/user-logout')
def user_logout():
    session.pop('user_id', None)
    session.pop('user_name', None)
    session.pop('user_email', None)
    session.pop('cart', None)
    flash("Logged out successfully!", "success")
    return redirect('/user-login')

# ================================================================
# ROUTE 20: USER PRODUCTS
# ================================================================
@app.route('/user/products')
def user_products():
    if 'user_id' not in session:
        flash("Please login to view products!", "danger")
        return redirect('/user-login')

    search = request.args.get('search', '')
    category_filter = request.args.get('category', '')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT category FROM products")
    categories = cursor.fetchall()

    query = "SELECT * FROM products WHERE 1=1"
    params = []

    if search:
        query += " AND name LIKE ?"
        params.append("%" + search + "%")

    if category_filter:
        query += " AND category = ?"
        params.append(category_filter)

    query += " ORDER BY product_id DESC"
    cursor.execute(query, params)
    products = cursor.fetchall()
    conn.close()

    cart = session.get('cart', {})
    cart_count = sum(item['quantity'] for item in cart.values())

    return render_template("user/user_products.html",
                           products=products,
                           categories=categories,
                           cart_count=cart_count)

# ================================================================
# ROUTE 21: USER PRODUCT DETAILS
# ================================================================
@app.route('/user/product/<int:product_id>')
def user_product_details(product_id):
    if 'user_id' not in session:
        flash("Please login!", "danger")
        return redirect('/user-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM products WHERE product_id = ?", (product_id,))
    product = cursor.fetchone()
    cursor.execute("SELECT * FROM products WHERE category=? AND product_id != ? LIMIT 4",
                   (product['category'] if product else '', product_id))
    related = cursor.fetchall()
    conn.close()

    if not product:
        flash("Product not found!", "danger")
        return redirect('/user/products')

    cart = session.get('cart', {})
    cart_count = sum(item['quantity'] for item in cart.values())

    return render_template("user/product_details.html", product=product, related=related, cart_count=cart_count)

# ================================================================
# ROUTE 22: ADD TO CART
# ================================================================
@app.route('/user/add-to-cart/<int:product_id>')
def add_to_cart(product_id):
    if 'user_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/user-login')

    if 'cart' not in session:
        session['cart'] = {}

    cart = session['cart']

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM products WHERE product_id=?", (product_id,))
    product = cursor.fetchone()
    conn.close()

    if not product:
        flash("Product not found.", "danger")
        return redirect('/user/products')

    pid = str(product_id)

    if pid in cart:
        cart[pid]['quantity'] += 1
    else:
        cart[pid] = {
            'name': product['name'],
            'price': float(product['price']),
            'image': product['image'],
            'quantity': 1
        }

    session['cart'] = cart
    flash(f"'{product['name']}' added to cart!", "success")
    return redirect('/user/cart')

# ================================================================
# ROUTE 23: VIEW CART
# ================================================================
@app.route('/user/cart')
def view_cart():
    if 'user_id' not in session:
        flash("Please login first!", "danger")
        return redirect('/user-login')

    cart = session.get('cart', {})
    grand_total = sum(item['price'] * item['quantity'] for item in cart.values())
    cart_count = sum(item['quantity'] for item in cart.values())

    return render_template("user/cart.html", cart=cart, grand_total=grand_total, cart_count=cart_count)

# ================================================================
# ROUTE 24: INCREASE QUANTITY
# ================================================================
@app.route('/user/cart/increase/<pid>')
def increase_quantity(pid):
    cart = session.get('cart', {})
    if pid in cart:
        cart[pid]['quantity'] += 1
    session['cart'] = cart
    return redirect('/user/cart')

# ================================================================
# ROUTE 25: DECREASE QUANTITY
# ================================================================
@app.route('/user/cart/decrease/<pid>')
def decrease_quantity(pid):
    cart = session.get('cart', {})
    if pid in cart:
        cart[pid]['quantity'] -= 1
        if cart[pid]['quantity'] <= 0:
            cart.pop(pid)
    session['cart'] = cart
    return redirect('/user/cart')

# ================================================================
# ROUTE 26: REMOVE ITEM FROM CART
# ================================================================
@app.route('/user/cart/remove/<pid>')
def remove_from_cart(pid):
    cart = session.get('cart', {})
    if pid in cart:
        cart.pop(pid)
    session['cart'] = cart
    flash("Item removed!", "success")
    return redirect('/user/cart')

# ================================================================
# ROUTE 27: CREATE RAZORPAY ORDER
# ================================================================
@app.route('/user/pay', methods=['GET', 'POST'])
def user_pay():
    if 'user_id' not in session:
        flash("Please login!", "danger")
        return redirect('/user-login')

    cart = session.get('cart', {})

    if not cart:
        flash("Your cart is empty!", "danger")
        return redirect('/user/products')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id=?", (session['user_id'],))
    user = cursor.fetchone()
    conn.close()

    total_amount = sum(item['price'] * item['quantity'] for item in cart.values())
    razorpay_amount = int(total_amount * 100)

    try:
        razorpay_order = razorpay_client.order.create({
            "amount": razorpay_amount,
            "currency": "INR",
            "payment_capture": "1"
        })
        session['razorpay_order_id'] = razorpay_order['id']
    except Exception as e:
        flash(f"Payment setup failed: {str(e)}", "danger")
        return redirect('/user/cart')

    cart_count = sum(item['quantity'] for item in cart.values())

    return render_template(
        "user/payment.html",
        amount=total_amount,
        key_id=config.RAZORPAY_KEY_ID,
        order_id=razorpay_order['id'],
        user=user,
        cart_count=cart_count
    )

# ================================================================
# ROUTE 28: VERIFY PAYMENT AND STORE ORDER
# ================================================================
@app.route('/verify-payment', methods=['POST'])
def verify_payment():
    if 'user_id' not in session:
        flash("Please login to complete the payment.", "danger")
        return redirect('/user-login')

    razorpay_payment_id = request.form.get('razorpay_payment_id')
    razorpay_order_id = request.form.get('razorpay_order_id')
    razorpay_signature = request.form.get('razorpay_signature')
    delivery_name = request.form.get('delivery_name', '')
    delivery_phone = request.form.get('delivery_phone', '')
    delivery_address = request.form.get('delivery_address', '')
    delivery_city = request.form.get('delivery_city', '')
    delivery_state = request.form.get('delivery_state', '')
    delivery_pincode = request.form.get('delivery_pincode', '')

    if not (razorpay_payment_id and razorpay_order_id and razorpay_signature):
        flash("Payment verification failed (missing data).", "danger")
        return redirect('/user/cart')

    payload = {
        'razorpay_order_id': razorpay_order_id,
        'razorpay_payment_id': razorpay_payment_id,
        'razorpay_signature': razorpay_signature
    }

    try:
        razorpay_client.utility.verify_payment_signature(payload)
    except Exception as e:
        app.logger.error("Razorpay signature verification failed: %s", str(e))
        flash("Payment verification failed. Please contact support.", "danger")
        return redirect('/user/cart')

    user_id = session['user_id']
    cart = session.get('cart', {})

    if not cart:
        flash("Cart is empty. Cannot create order.", "danger")
        return redirect('/user/products')

    total_amount = sum(item['price'] * item['quantity'] for item in cart.values())
    full_address = f"{delivery_name}, {delivery_phone}, {delivery_address}, {delivery_city}, {delivery_state} - {delivery_pincode}"

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO orders (user_id, razorpay_order_id, razorpay_payment_id, amount, payment_status, delivery_address)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (user_id, razorpay_order_id, razorpay_payment_id, total_amount, 'paid', full_address))

        order_db_id = cursor.lastrowid

        for pid_str, item in cart.items():
            product_id = int(pid_str)
            cursor.execute("""
                INSERT INTO order_items (order_id, product_id, product_name, quantity, price)
                VALUES (?, ?, ?, ?, ?)
            """, (order_db_id, product_id, item['name'], item['quantity'], item['price']))

        conn.commit()
        session.pop('cart', None)
        session.pop('razorpay_order_id', None)

        flash("Payment successful and order placed!", "success")
        return redirect(f"/user/order-success/{order_db_id}")

    except Exception as e:
        conn.rollback()
        app.logger.error("Order storage failed: %s\n%s", str(e), traceback.format_exc())
        flash("There was an error saving your order. Contact support.", "danger")
        return redirect('/user/cart')

    finally:
        cursor.close()
        conn.close()

# ================================================================
# ROUTE 29: ORDER SUCCESS
# ================================================================
@app.route('/user/order-success/<int:order_db_id>')
def order_success(order_db_id):
    if 'user_id' not in session:
        flash("Please login!", "danger")
        return redirect('/user-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT o.*, u.name as customer_name, u.email as customer_email, u.phone as customer_phone 
        FROM orders o 
        JOIN users u ON o.user_id = u.user_id 
        WHERE o.order_id=? AND o.user_id=?
    """, (order_db_id, session['user_id']))
    order = cursor.fetchone()
    cursor.execute("SELECT * FROM order_items WHERE order_id=?", (order_db_id,))
    items = cursor.fetchall()
    conn.close()

    if not order:
        flash("Order not found.", "danger")
        return redirect('/user/products')

    order = dict(order)
    if order.get('created_at') and isinstance(order['created_at'], str):
        try:
            order['created_at'] = datetime.strptime(order['created_at'][:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            order['created_at'] = None

    cart_count = 0
    return render_template("user/order_success.html", order=order, items=items, cart_count=cart_count)

# ================================================================
# ROUTE 30: MY ORDERS
# ================================================================
@app.route('/user/my-orders')
def my_orders():
    if 'user_id' not in session:
        flash("Please login!", "danger")
        return redirect('/user-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM orders WHERE user_id=? ORDER BY created_at DESC", (session['user_id'],))
    raw_orders = cursor.fetchall()
    conn.close()

    orders = []
    for row in raw_orders:
        order = dict(row)
        if order.get('created_at') and isinstance(order['created_at'], str):
            try:
                order['created_at'] = datetime.strptime(order['created_at'][:19], '%Y-%m-%d %H:%M:%S')
            except ValueError:
                order['created_at'] = None
        orders.append(order)

    cart = session.get('cart', {})
    cart_count = sum(item['quantity'] for item in cart.values())

    return render_template("user/my_orders.html", orders=orders, cart_count=cart_count)

# ================================================================
# ROUTE 31: DOWNLOAD INVOICE
# ================================================================
@app.route("/user/download-invoice/<int:order_id>")
def download_invoice(order_id):
    if 'user_id' not in session:
        flash("Please login!", "danger")
        return redirect('/user-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT o.*, u.name as customer_name, u.email as customer_email, 
               u.phone as customer_phone, u.address as customer_address
        FROM orders o 
        JOIN users u ON o.user_id = u.user_id 
        WHERE o.order_id=? AND o.user_id=?
    """, (order_id, session['user_id']))
    order = cursor.fetchone()
    cursor.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    items = cursor.fetchall()
    conn.close()

    if not order:
        flash("Order not found.", "danger")
        return redirect('/user/my-orders')

    order = dict(order)
    if order.get('created_at') and isinstance(order['created_at'], str):
        try:
            order['created_at'] = datetime.strptime(order['created_at'][:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            order['created_at'] = None

    html = render_template("user/invoice.html", order=order, items=items)
    pdf = generate_pdf(html)

    if not pdf:
        flash("Error generating PDF", "danger")
        return redirect('/user/my-orders')

    response = make_response(pdf.getvalue())
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = f"attachment; filename=SmartCart_Invoice_{order_id}.pdf"
    return response

# ================================================================
# ROUTE 32: ADMIN ORDER MANAGEMENT  ← FIXED
# ================================================================
@app.route('/admin/orders')
def admin_orders():
    if 'admin_id' not in session:
        flash("Please login!", "danger")
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT o.*, u.name as user_name, u.email as user_email 
        FROM orders o 
        JOIN users u ON o.user_id = u.user_id 
        ORDER BY o.created_at DESC
    """)
    raw_orders = cursor.fetchall()
    conn.close()

    orders = []
    for row in raw_orders:
        order = dict(row)
        if order.get('created_at') and isinstance(order['created_at'], str):
            try:
                order['created_at'] = datetime.strptime(order['created_at'][:19], '%Y-%m-%d %H:%M:%S')
            except ValueError:
                order['created_at'] = None
        orders.append(order)

    return render_template("admin/admin_orders.html", orders=orders)

# ================================================================
# ROUTE 33: ADMIN VIEW ORDER DETAILS
# ================================================================
# AFTER
@app.route('/admin/order/<int:order_id>')
def admin_view_order(order_id):
    if 'admin_id' not in session:
        flash("Please login!", "danger")
        return redirect('/admin-login')

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT o.*, u.name as user_name, u.email as user_email, u.phone as user_phone
        FROM orders o 
        JOIN users u ON o.user_id = u.user_id 
        WHERE o.order_id=?
    """, (order_id,))
    order = cursor.fetchone()
    cursor.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    items = cursor.fetchall()
    conn.close()

    if not order:
        flash("Order not found!", "danger")
        return redirect('/admin/orders')

    order = dict(order)
    if order.get('created_at') and isinstance(order['created_at'], str):
        try:
            order['created_at'] = datetime.strptime(order['created_at'][:19], '%Y-%m-%d %H:%M:%S')
        except ValueError:
            order['created_at'] = None

    return render_template("admin/admin_order_detail.html", order=order, items=items)

# ================================================================
# ROUTE 34: USER PROFILE
# ================================================================
@app.route('/user/profile', methods=['GET', 'POST'])
def user_profile():
    if 'user_id' not in session:
        flash("Please login!", "danger")
        return redirect('/user-login')

    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'GET':
        cursor.execute("SELECT * FROM users WHERE user_id=?", (session['user_id'],))
        user = cursor.fetchone()
        conn.close()
        cart = session.get('cart', {})
        cart_count = sum(item['quantity'] for item in cart.values())
        return render_template("user/user_profile.html", user=user, cart_count=cart_count)

    name = request.form['name']
    phone = request.form.get('phone', '')
    address = request.form.get('address', '')

    cursor.execute("UPDATE users SET name=?, phone=?, address=? WHERE user_id=?",
                   (name, phone, address, session['user_id']))
    conn.commit()
    conn.close()

    session['user_name'] = name
    flash("Profile updated successfully!", "success")
    return redirect('/user/profile')


# ------------------------- RUN APP ------------------------
if __name__ == '__main__':
    init_db()  # Auto-create tables on first run
    app.run(debug=True)