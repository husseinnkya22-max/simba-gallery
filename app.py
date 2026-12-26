from flask import Flask, request, redirect, url_for, session, render_template, flash , jsonify,abort
import atexit
import psycopg2
from psycopg2.pool import ThreadedConnectionPool
from psycopg2.extras import RealDictCursor
import os
from dotenv import load_dotenv
import cloudinary
import cloudinary.uploader
import cloudinary.api
from cloudinary import CloudinaryImage
from authlib.integrations.flask_client import OAuth
import secrets
from functools import wraps
import requests
from payment import (
    generate_tx_ref,
    create_payment,
    verify_payment
)


app = Flask(__name__)


load_dotenv()

DATABASE_URL = os.getenv('DATABASE_URL')
SECRET_KEY = os.getenv('SECRET_KEY')
GOOGLE_CLIENT_ID=os.getenv('GOOGLE_CLIENT_ID')
GOOGLE_CLIENT_SECRET=os.getenv('GOOGLE_CLIENT_SECRET')
ADMIN_SLUG = os.environ.get('ADMIN_LOGIN_SLUG')
FLUTTER_WAVE=os.getenv('FLUTTERWAVE_KEY')
APP_BASE_URL = os.environ["APP_BASE_URL"].rstrip("/")


app.secret_key = SECRET_KEY

cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True
)


if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set in the .env file")

# Global connection pool initialization
db_pool = ThreadedConnectionPool(
    minconn=1,
    maxconn=10,
    dsn=DATABASE_URL,
    sslmode="require"
)

# Automatically close all pooled connections when app stops
@atexit.register
def close_db_pool():
    if db_pool:
        db_pool.closeall()

oauth = OAuth(app)
google = oauth.register(
    name='google',
    client_id=GOOGLE_CLIENT_ID,
    client_secret=GOOGLE_CLIENT_SECRET,
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'}
)

def upload_to_cloudinary(file):
    if file and file.filename != '':
        result = cloudinary.uploader.upload(file, folder="images")
        return result['secure_url'],result['public_id']
    return None  # Returns None if the user left this image slot empty


def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # If the user does NOT have the admin session flag, pretend the page doesn't exist
        if not session.get('is_admin'):
            abort(404)
        return f(*args, **kwargs)
    return decorated_function


@app.route(f'/{ADMIN_SLUG}', methods=['GET', 'POST'])
def admin_login():
    # If already logged in, skip straight to the dashboard
    if session.get('is_admin'):
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        entered_user = request.form.get('username', '')
        entered_pass = request.form.get('password', '')

        correct_user = os.environ.get('ADMIN_USERNAME', '')
        correct_pass = os.environ.get('ADMIN_PASSWORD', '')

        # secrets.compare_digest prevents timing attacks when checking passwords
        user_match = secrets.compare_digest(entered_user, correct_user)
        pass_match = secrets.compare_digest(entered_pass, correct_pass)

        if user_match and pass_match:
            session['is_admin'] = True
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid credentials.')

    return render_template('admin_login.html')



@app.route('/admin-dashboard')
@admin_required
def admin_dashboard():
    return render_template('admin_dash.html')

@app.route('/track_order',methods=['POST','GET'])
@admin_required
def admin_order_track():
    data=[]
    action=request.form.get('action')
    if action=='filter':
        status=request.form.get('status')

        data,error=select_order(status)

        if not data:
            flash(f'no data available:{error}')
            return redirect(url_for('admin_order_track'))

    if action=='capcha':
        product_id=request.form.get('product_id')
        

        return redirect(url_for('order',product_id=product_id))
        
            
    return render_template('track_order.html',data=data)

@app.route('/order',methods=['POST','GET'])
@admin_required
def order():

    product_id=request.args.get('product_id')
    print(product_id)

    data,error=select_track(product_id)

    if not data:
        flash(f'no data found:{error}')

    if request.method=='POST':
       status=request.form.get('status')
       product_id=request.form.get('product_id')

       values=[status,product_id]
       good,bad=update_track(values)

       if not good:
          flash(f'fail to update status:{bad}')
          return redirect(url_for('admin_order_track'))

       else:
           return redirect(url_for('admin_order_track'))

    return render_template('order.html',data=data)

def select_track(value):
    sql="""
    SELECT product_id,account_id,username,email,product_name,product_price,total_price,quantity,order_id,status
    FROM carts
    WHERE product_id=%s
"""

    conn = None
    try:
                        conn = db_pool.getconn()
                        with conn.cursor(cursor_factory=RealDictCursor) as cur:
                            cur.execute(sql,(value,))
                            results = cur.fetchone()
                        return results, None
    except Exception as e:
                        return None, str(e)
    finally:
                        if conn:
                            db_pool.putconn(conn)


def update_track(values):
   sql="""
   UPDATE carts
   SET status=%s
   WHERE product_id=%s
"""
   conn = None
   try:
                   conn = db_pool.getconn()
                   with conn.cursor() as cur:
                       cur.execute(sql, (values))
                   conn.commit()
                   return True, None
   except Exception as e:
                   if conn:
                       conn.rollback()
                   return False, str(e)
   finally:
                   if conn:
                       db_pool.putconn(conn)

# 5. Admin Logout
@app.route('/admin-logout')
@admin_required
def admin_logout():
    session.pop('is_admin', None)
    return redirect('/')

@app.route('/health')
def check_health():
    return "OK", 200


@app.route('/')
def home():
    return render_template("index.html")


@app.route('/sign')
def sign():
    if 'account_id' in session:
        return redirect(url_for('shop_dashboard'))

    return render_template('login.html')

@app.route("/about")
def about_gallery():
    return render_template("about.html")

@app.route("/contact")
def contact_gallery():
    return render_template("contact.html")


@app.route('/login')
def login():

    if 'account_id' in session:
        return redirect(url_for('userdash'))

    session['login_time'] = request.args.get('local_time')
    session['timezone'] = request.args.get('timezone')

    
    redirect_uri = url_for('callback', _external=True)
    return google.authorize_redirect(redirect_uri)


def select_order(value):
    sql="""
    SELECT product_id,account_id,username,email,product_name,product_price,total_price,quantity,order_id,status
    FROM carts
    WHERE status=%s
"""

    conn = None
    try:
                    conn = db_pool.getconn()
                    with conn.cursor(cursor_factory=RealDictCursor) as cur:
                        cur.execute(sql,(value,))
                        results = cur.fetchall()
                    return results, None
    except Exception as e:
                    return None, str(e)
    finally:
                    if conn:
                        db_pool.putconn(conn)
    

@app.route('/callback')
def callback():
    token = google.authorize_access_token()
    user = token['userinfo']
    
    session['account_id']=user['sub']
    session['username']=user['name']
    session['email']=user['email']
    
    return redirect(url_for('shop_dashboard'))


@app.route('/user_dash',methods=['POST','GET'])
def userdash():
    if 'account_id' not in session:
        return redirect(url_for('sign'))

    username=session['username']
    print(username)

    return render_template('user_dashboard.html',username=username)


@app.route('/create_art',methods=['POST','GET'])
@admin_required
def new_art():

    if request.method=='POST':
        cover_image=request.files['cover_image']
        image1=request.files['image1']
        image2=request.files['image2']
        name=request.form.get('art_name')
        category=request.form.get('category')
        country=request.form.get('country')
        price=request.form.get('price')
        details=request.form.get('details')

        cover_url,cover_id=upload_to_cloudinary(cover_image)
        image1_url,image1_id=upload_to_cloudinary(image1)
        image2_url,image2_id=upload_to_cloudinary(image2)

        
        values=[cover_id,image1_id,image2_id ,cover_url,image1_url,image2_url,name,category,country,price,details]

        success,error = art_create(values)

        if not success:
            flash(f'fail to add art information:{error}')

            return redirect(url_for('new_art'))
        else:
            flash('art information added successfully')

        return redirect(url_for('new_art'))
        

    return render_template('create_art.html')

def art_create(values):
   sql="""
   INSERT INTO art_bank(cover_id,image1_id,image2_id,cover_image,image1,image2,name,category,country,price,details)
   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
"""

   conn = None
   try:
        conn = db_pool.getconn()
        with conn.cursor() as cur:
            cur.execute(sql, values)
        conn.commit()
        return True, None
   except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
   finally:
        if conn:
            db_pool.putconn(conn)

@app.route('/admin_shop',methods=['POST','GET'])
@admin_required
def admin_shop():
    action=request.form.get('action')
    
    select=[]
    
    if action=='category':
       category=request.form.get('category')

       select,fail=art_card_admin(category)

       if not select:
            flash(f'not data found:{fail}')

    elif action=='title':
        pname=request.form.get('pname')
        name=f"%{pname}%"

        select,opps=admin_select_title(name)

        if not select:
            flash(f'no data found{opps}')




    return render_template('admin_shop.html',select=select)

def admin_select_title(value):
    sql="""
   SELECT id,cover_image,name,category,country,price
   FROM art_bank
   WHERE name ILIKE %s
"""

    conn = None
    try:
            conn = db_pool.getconn()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql,(value,))
                results = cur.fetchall()
            return results, None
    except Exception as e:
            return None, str(e)
    finally:
            if conn:
                db_pool.putconn(conn)


@app.route('/admin_action', methods=['POST','GET'])
@admin_required
def admin_search():
    action=request.form.get('action')

    search_cat=None
   
    if action=="category_search":
        category=request.form.get('category')
        search_cat,error_cat=category_search(category)

        print(error_cat)

        if not search_cat:
            flash(f'Data not found:{error_cat}')
            print(error_cat)
            return redirect(url_for('admin_search'))


    if action=="delete_product":
        product_id=request.form.get('product_id')
        cover=request.form.get('cover_id')
        image1=request.form.get('image1_id')
        image2=request.form.get('image2_id')

        delete_three_images(cover,image1,image2)



        good,bad=delete_single_product(product_id)

        if not good:
            flash(f'Fail to delete product:{bad}')
            return redirect(url_for('admin_search'))

        else:
            flash(f'successfull delete')

    if action=="update_product":
        product_id=request.form.get('product_id')
    
        return redirect(url_for('update_route',product_id=product_id))


    return render_template('view_product.html',search_cat=search_cat)



@app.route('/update_route', methods=['POST', 'GET'])
@admin_required
def update_route():
    product_id=request.args.get('product_id')

    check,fail=select_detail(product_id)

    if not check:
        flash(f'no data found:{fail}')
        

    if request.method == 'POST':
        product_id = request.form.get('product_id')
        product_name = request.form.get('pname')
        product_category = request.form.get('pcategory')
        product_price = request.form.get('price')
        product_country = request.form.get('country')
        product_detail = request.form.get('detail')

        # Old URLs & old public_ids from hidden inputs
        old_cover = request.form.get('old_cover_image')
        old_cover_id = request.form.get('old_cover_public_id')

        old_img1 = request.form.get('old_image1')
        old_img1_id = request.form.get('old_image1_public_id')

        old_img2 = request.form.get('old_image2')
        old_img2_id = request.form.get('old_image2_public_id')

        # Replace images and get updated (url, public_id) pairs
        cover_url, cover_pub_id = replace_image(request.files.get('cover_image'), old_cover, old_cover_id)
        img1_url, img1_pub_id = replace_image(request.files.get('image1'), old_img1, old_img1_id)
        img2_url, img2_pub_id = replace_image(request.files.get('image2'), old_img2, old_img2_id)

        values = [
            product_name, product_category, product_country,
            product_price, product_detail,
            cover_url, cover_pub_id,
            img1_url, img1_pub_id,
            img2_url, img2_pub_id,
            product_id
        ]

        success, error = update_product(values)

        if not success:
            flash(f'Fail to update product: {error}')
        else:
            flash('Updated successfully!')

        return redirect(url_for('update_route', product_id=product_id))

         


    return render_template('update_product.html',check=check)




def delete_three_images(cover_public_id, image1_public_id, image2_public_id):
    for public_id in [cover_public_id, image1_public_id, image2_public_id]:
        if public_id:  # Safely skips any slot that is None or empty
            cloudinary.uploader.destroy(public_id)


def category_search(category):
    sql="""
    SELECT id,name,category,cover_image,price,country,details,status,cover_id,image1_id,image2_id
    FROM art_bank
    WHERE category=%s
    """
    conn = None
    try:
        conn = db_pool.getconn()
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(sql, (category,))
            results = cur.fetchall()
        return results, None
    except Exception as e:
        return None, str(e)
    finally:
        if conn:
            db_pool.putconn(conn)


def delete_single_product(product_id):
    sql="""
    DELETE FROM art_bank
    WHERE id=%s
    """
    conn = None
    try:
        conn = db_pool.getconn()
        with conn.cursor() as cur:
            cur.execute(sql, (product_id,))
        conn.commit()
        return True, None
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            db_pool.putconn(conn)

def update_product(values):
    sql="""
    UPDATE art_bank
    SET name=%s, category=%s, country=%s, price=%s, details=%s,cover_image=%s,cover_id=%s,image1=%s,image1_id=%s,image2=%s,image2_id=%s
    WHERE id=%s
    """
    conn = None
    try:
        conn = db_pool.getconn()
        with conn.cursor() as cur:
            cur.execute(sql, (values))
        conn.commit()
        return True, None
    except Exception as e:
        if conn:
            conn.rollback()
        return False, str(e)
    finally:
        if conn:
            db_pool.putconn(conn)



def replace_image(new_file, old_url, old_public_id, folder="images"):
    """Uploads new image, deletes old one using stored public_id, and returns (url, public_id)."""
    if new_file and new_file.filename != '':
        # 1. Upload new image to Cloudinary
        upload_result = cloudinary.uploader.upload(new_file, folder=folder)
        new_url = upload_result['secure_url']
        new_public_id = upload_result['public_id']

        # 2. Delete old image directly using the stored public_id
        if old_public_id:
            cloudinary.uploader.destroy(old_public_id)

        return new_url, new_public_id

    # No new file selected -> keep existing URL and public_id
    return old_url, old_public_id




@app.route('/shop_dash', methods=['POST','GET'])
def shop_dashboard():

    if 'account_id' not in session:
        return redirect(url_for('sign'))

    username=session['username']
    account_id=session['account_id']
    email=session['email']
    login_time=session['login_time']
    timezone=session['timezone']
    values=[account_id,username,email,login_time,timezone]

    save,bad=save_user(values)

    if not save:
        print('fail to catch the logins:',bad)

    trafs,nose=traffic_user(values)

    if not trafs:
        print('fail to save traffic',nose)


    print('credentials for profile')
    print('username:',username,'account_id:',account_id,'email:',email,'login_time:',login_time,'timezone:',timezone)
    select,down=art_card()

    if select is None:
        flash(f'Fail to load product information:{down}')
        select = []
    if request.method=='POST':
        product_id=request.form.get('product_id')

        return redirect(url_for('view_detail',product_id=product_id))

    

    return render_template('shop_dash.html', select=select)

def art_card_admin(value):
    sql="""
    SELECT id,cover_image,name,category,country,price
    FROM art_bank
    WHERE category=%s AND status='available'  
"""
    conn = None
    try:
                conn = db_pool.getconn()
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(sql,(value,))
                    results = cur.fetchall()
                return results, None
    except Exception as e:
                return None, str(e)
    finally:
                if conn:
                    db_pool.putconn(conn)

                
def art_card():
    sql="""
    SELECT id,cover_image,name,category,country,price
    FROM art_bank
    WHERE status='available'
"""
   

    conn = None
    try:
            conn = db_pool.getconn()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql)
                results = cur.fetchall()
            return results, None
    except Exception as e:
            return None, str(e)
    finally:
            if conn:
                db_pool.putconn(conn)
    

@app.route('/detail', methods=['POST', 'GET'])
def view_detail():

    if 'account_id' not in session:
        return redirect(url_for('sign'))

    
    if request.method == "POST":
        product_id = request.form.get('product_id')
        product_name = request.form.get('product_name')
        category = request.form.get('product_category')
        quantity = request.form.get('quantity')
        price = request.form.get('price')
        account_id = session['account_id']
        username = session['username']
        total_price = request.form.get('total_price')
        email=session['email']

        values = [account_id, username, product_id, product_name, price, quantity, category, total_price,email]
        take, roose = user_cart(values)

        if not take:
            print('fail to add in the cart', roose)
            flash(f'Failed to add to cart: {roose}')
        else:
            flash('Added to cart!')

        return redirect(url_for('view_detail', product_id=product_id))

    # Only runs on GET requests
    product_id = request.args.get('product_id')
    select, miss = select_detail(product_id)

    if not select:
        flash(f'no details found:{miss}')
        return redirect(url_for('shop_dashboard'))

    return render_template('product_detail.html', select=select)


def select_detail(value):
    sql="""
    SELECT id,name,image1,image1_id,image2,image2_id,cover_image,cover_id,category,country,price,details
    FROM art_bank
    WHERE id=%s
"""

    conn = None
    try:
            conn = db_pool.getconn()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql,(value,))
                results = cur.fetchone()
            return results, None
    except Exception as e:
            return None, str(e)
    finally:
            if conn:
                db_pool.putconn(conn)



def select_title(value):
    sql="""
   SELECT id,name,image1,image2,cover_image,image1_id,image2_id,cover_id
   FROM art_bank
   WHERE name ILIKE %s
"""

    conn = None
    try:
            conn = db_pool.getconn()
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql,(value,))
                results = cur.fetchall()
            return results, None
    except Exception as e:
            return None, str(e)
    finally:
            if conn:
                db_pool.putconn(conn)

def save_user(values):
    sql="""
    INSERT INTO profile(id,username,email,login_time,zone)
    VALUES(%s,%s,%s,%s,%s)
    ON CONFLICT (id) DO NOTHING
"""

    conn = None
    try:
            conn = db_pool.getconn()
            with conn.cursor() as cur:
                cur.execute(sql, values)
            conn.commit()
            return True, None
    except Exception as e:
            if conn:
                conn.rollback()
            return False, str(e)
    finally:
            if conn:
                db_pool.putconn(conn)
    
def traffic_user(values):
    sql="""
        INSERT INTO traffic(id,username,email,time,timezone)
        VALUES(%s,%s,%s,%s,%s)
        ON CONFLICT (id) DO NOTHING
"""

    conn = None
    try:
                conn = db_pool.getconn()
                with conn.cursor() as cur:
                    cur.execute(sql, values)
                conn.commit()
                return True, None
    except Exception as e:
                if conn:
                    conn.rollback()
                return False, str(e)
    finally:
                if conn:
                    db_pool.putconn(conn)
        

@app.route('/cart',methods=['POST','GET'])
def add_cart():

    if 'account_id' not in session:
        return redirect(url_for('sign'))

    account=session['account_id']
    username=session['username']
    select,fail=select_cart(account)
    

    if not select:
        print('fail to select from the cart:',fail)

    action=request.form.get('action')

    if action=='buy':
        account_id=request.form.get('account_id')
        username=session['username']
        product_id=request.form.get('product_id')
        pname=request.form.get('pname')
        category=request.form.get('category')
        quantity=request.form.get('quantity')
        price=request.form.get('total_price')
        email=session['email']
        currency="USD"
        status='pending'
        payment_type="card"


        if not username or not email or "@" not in email:
           return "Invalid customer information", 400


        tx_ref = generate_tx_ref()

        values=[tx_ref,payment_type,price,currency,status,product_id]

        good,bad=update_buy(values)

        if not good:
            print(f'fail to update payment{bad}')


        redirect_url = f"{APP_BASE_URL}/payment/callback"

        try:

            payment_link = create_payment(
            tx_ref=tx_ref,
            amount=price,
            currency=currency,
            email=email,
            name=username,
            redirect_url=redirect_url
        )

            return redirect(payment_link, code=303)

        except (requests.RequestException, ValueError,
            KeyError, TypeError):

            return "Unable to initiate payment", 502

 

    if action=='update':
        account_id=request.form.get('account_id')
        username=request.form.get('username')
        product_id=request.form.get('product_id')
        pname=request.form.get('pname')
        category=request.form.get('category')
        quantity=request.form.get('quantity')
        price=request.form.get('price')
        email=request.form.get('email')
       
        values=[quantity,price,product_id]
        
        success,opps=update_cart(values)
        
        if not success:
            flash(f'fail to update cart:{opps}')

        else:
            flash(f'update successfull')
            return redirect(url_for('add_cart'))



    if action=='delete':
        account_id=request.form.get('account_id')
        username=request.form.get('username')
        product_id=request.form.get('product_id')
        pname=request.form.get('pname')
        category=request.form.get('category')
        quantity=request.form.get('quantity')
        price=request.form.get('price')
        email=request.form.get('email')


        get,fog=delete_cart(product_id)

        if not get:
           flash(f'fail to delete:{fog}')

        else:
            flash(f'successfull delete')
            return redirect(url_for('add_cart'))



    return render_template('cart.html',select=select,username=username)

def user_cart(values):
    sql="""
   INSERT INTO carts(account_id,username,product_id,product_name,product_price,quantity,category,total_price,email)
   VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)
   ON CONFLICT (product_id) DO NOTHING

"""
    conn = None
    try:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute(sql, values)
                    conn.commit()
                    return True, None
    except Exception as e:
                    if conn:
                        conn.rollback()
                    return False, str(e)
    finally:
                    if conn:
                        db_pool.putconn(conn)



def select_cart(value):
    sql="""
      SELECT product_id,product_name,quantity,product_price,category,username,email,status
      FROM carts
      WHERE account_id =%s 
    """

    conn = None
    try:
                conn = db_pool.getconn()
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(sql,(value,))
                    results = cur.fetchall()
                return results, None
    except Exception as e:
                return None, str(e)
    finally:
                if conn:
                    db_pool.putconn(conn)

def update_cart(values):
    sql="""
    UPDATE carts
    SET quantity=%s,total_price=%s
    WHERE product_id=%s
"""

    conn = None
    try:
            conn = db_pool.getconn()
            with conn.cursor() as cur:
                cur.execute(sql, (values))
            conn.commit()
            return True, None
    except Exception as e:
            if conn:
                conn.rollback()
            return False, str(e)
    finally:
            if conn:
                db_pool.putconn(conn)
    

def delete_cart(values):
    sql="""
    DELETE FROM carts
    WHERE product_id=%s
"""
    conn = None
    try:
                conn = db_pool.getconn()
                with conn.cursor() as cur:
                    cur.execute(sql, (values,))
                conn.commit()
                return True, None
    except Exception as e:
                if conn:
                    conn.rollback()
                return False, str(e)
    finally:
                if conn:
                    db_pool.putconn(conn)


def update_buy(values):
    sql="""
    UPDATE carts
    SET order_id=%s,payment_type=%s,total_price=%s,currency=%s,status=%s
    WHERE product_id=%s
    """

    conn = None
    try:
                conn = db_pool.getconn()
                with conn.cursor() as cur:
                    cur.execute(sql, (values))
                conn.commit()
                return True, None
    except Exception as e:
                if conn:
                    conn.rollback()
                return False, str(e)
    finally:
                if conn:
                    db_pool.putconn(conn)

         

@app.route('/payment/callback', methods=['GET'])
def payment_callback():

    tx_ref = request.args.get('tx_ref')

    transaction_id = request.args.get(
        'product_id', type=int
    )

    status = request.args.get('status')

    print("Callback reached")
    print("Reference:", tx_ref)
    print("Transaction ID:", transaction_id)
    print("Callback status:", status)

    if not tx_ref or not transaction_id:
        return "Payment is not confirmed", 400

    # Retrieve the original payment from PostgreSQL
    payment,fail = get_pay(transaction_id)
    
    if not payment:
        print(f'payment fail {fail}')

    if not payment:
        print("Payment record not found:", error)
        return "Payment record not found", 404

    try:

        # Verify payment with Flutterwave API
        verified = verify_payment(
            transaction_id=payment.product_id,
            tx_ref=payment.tx_ref,
            expected_amount=payment.total_price,
            expected_currency=payment.currency
        )

        if verified is None:
            print("Payment verification failed")
            return "Payment not verified", 202

        # Update PostgreSQL after verification
        success, error = update_payment(
            verified['transaction_id']
        )

        if not success:
            print("Database update failed:", error)
            return "Payment verified but not saved", 500

        return "Payment successful!"

    except (requests.RequestException, ValueError,
            KeyError, TypeError, ArithmeticError):

        return "Unable to verify payment", 502



def get_pay(value):
    sql="""
    SELECT total_price,currency,order_id
    WHERE product_id=%s
"""

    conn = None
    try:
                conn = db_pool.getconn()
                with conn.cursor(cursor_factory=RealDictCursor) as cur:
                    cur.execute(sql,(value,))
                    results = cur.fetchone()
                return results, None
    except Exception as e:
                return None, str(e)
    finally:
                if conn:
                    db_pool.putconn(conn)

def update_payment(values):

    sql="""
    UPDATE carts
    SET status='paid'
    WHERE product_id=%s
    """

    conn = None
    try:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute(sql, (values))
                    conn.commit()
                    return True, None
    except Exception as e:
                    if conn:
                        conn.rollback()
                    return False, str(e)
    finally:
                    if conn:
                        db_pool.putconn(conn)


@app.route('/collection',methods=['POST','GET'])
def collect():
    select,errors=art_card()

    if not select:
       flash(f'no data found:{errors}')

    return render_template('collection.html', select=select)




@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('sign'))



if __name__ == '__main__':
    app.run(debug=True)
