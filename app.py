import os
import sqlite3
import random
from datetime import datetime, timedelta
from flask import Flask, render_template, jsonify, request, g

app = Flask(__name__)
DATABASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'database.sqlite')

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DATABASE)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON;")
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

def init_db():
    with app.app_context():
        db = get_db()
        cursor = db.cursor()
        
        # 1. Products
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                description TEXT,
                category TEXT,
                price REAL NOT NULL,
                quantity INTEGER NOT NULL DEFAULT 0,
                allocated_qty INTEGER NOT NULL DEFAULT 0,
                threshold INTEGER NOT NULL DEFAULT 10,
                reorder_qty INTEGER NOT NULL DEFAULT 50,
                zone TEXT NOT NULL,
                shelf TEXT NOT NULL
            )
        ''')
        
        # 2. Orders
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_number TEXT UNIQUE NOT NULL,
                customer_name TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('Pending', 'Allocated', 'Picking', 'Packing', 'Quality Check', 'Dispatched')),
                priority TEXT NOT NULL CHECK (priority IN ('Normal', 'Express', 'Urgent')),
                order_date DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                dispatch_date DATETIME,
                notes TEXT
            )
        ''')
        
        # 3. Order Items
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS order_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                allocated_qty INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL CHECK (status IN ('Pending', 'Allocated', 'Picked', 'Damaged', 'Missing')),
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE RESTRICT
            )
        ''')
        
        # 4. Damaged Items
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS damaged_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                order_id INTEGER,
                quantity INTEGER NOT NULL CHECK (quantity > 0),
                status TEXT NOT NULL CHECK (status IN ('Reported', 'Replaced', 'Written Off')),
                reported_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                notes TEXT,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE RESTRICT,
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE SET NULL
            )
        ''')
        
        # 5. Inventory Logs
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS inventory_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                change_type TEXT NOT NULL CHECK (change_type IN ('Stock In', 'Allocation', 'Deallocation', 'Fulfillment', 'Damage', 'Correction')),
                quantity INTEGER NOT NULL,
                previous_qty INTEGER NOT NULL,
                new_qty INTEGER NOT NULL,
                notes TEXT,
                timestamp DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE RESTRICT
            )
        ''')
        
        # 6. Bottleneck Logs (Tracks state duration)
        cursor.execute('''
            CREATE TABLE IF NOT EXISTS bottleneck_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id INTEGER NOT NULL,
                stage TEXT NOT NULL,
                entered_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                exited_at DATETIME,
                FOREIGN KEY (order_id) REFERENCES orders(id) ON DELETE CASCADE
            )
        ''')
        
        db.commit()
        
        # Seed initial data if products table is empty
        cursor.execute("SELECT COUNT(*) FROM products")
        if cursor.fetchone()[0] == 0:
            seed_data(db)

def seed_data(db):
    cursor = db.cursor()
    initial_products = [
        # Electronics (Zone A)
        ("ELEC-TV-001", "Smart LED TV 55\"", "4K Ultra HD smart television with built-in voice control.", "Electronics", 499.99, 12, 10, 20, "Zone A", "A-01"),
        ("ELEC-HP-002", "Wireless Headphones", "Active noise cancelling bluetooth over-ear headphones.", "Electronics", 129.99, 3, 5, 25, "Zone A", "A-02"),
        ("ELEC-KB-003", "Mechanical Keyboard", "RGB backlit keyboard with custom mechanical blue switches.", "Electronics", 79.99, 25, 10, 30, "Zone A", "A-03"),
        ("ELEC-MS-004", "Wireless Gaming Mouse", "High-precision gaming mouse with adjustable DPI.", "Electronics", 49.99, 35, 15, 40, "Zone A", "A-04"),
        ("ELEC-SSD-005", "1TB Portable SSD", "Ultra-fast external solid-state drive.", "Electronics", 99.99, 18, 8, 20, "Zone A", "A-05"),
        # Home & Kitchen (Zone B)
        ("HOME-CF-001", "Espresso Coffee Maker", "15-bar pump espresso machine with milk frother.", "Home & Kitchen", 189.99, 8, 5, 15, "Zone B", "B-01"),
        ("HOME-VC-002", "Cordless Stick Vacuum", "Lightweight vacuum cleaner with powerful suction.", "Home & Kitchen", 229.99, 10, 5, 15, "Zone B", "B-02"),
        ("HOME-DL-003", "LED Desk Lamp", "Dimmable desk lamp with USB charging port.", "Home & Kitchen", 29.99, 50, 15, 50, "Zone B", "B-03"),
        ("HOME-EC-004", "Ergonomic Office Chair", "High-back mesh chair with lumbar support.", "Home & Kitchen", 159.99, 5, 4, 10, "Zone B", "B-04"),
        ("HOME-WM-005", "Insulated Water Bottle", "Stainless steel double-wall water bottle 32oz.", "Home & Kitchen", 24.99, 80, 20, 100, "Zone B", "B-05"),
        # Fitness & Lifestyle (Zone C)
        ("FIT-YM-001", "Premium Yoga Mat", "Eco-friendly thick non-slip exercise mat.", "Fitness", 39.99, 40, 10, 30, "Zone C", "C-01"),
        ("FIT-SW-002", "Smart Fitness Watch", "GPS smartwatch with heart rate monitor.", "Fitness", 199.99, 4, 6, 20, "Zone C", "C-02"),
        ("FIT-DB-003", "Adjustable Dumbbell Set", "Space-saving adjustable weights up to 50 lbs.", "Fitness", 299.99, 6, 3, 10, "Zone C", "C-03"),
        ("FIT-FR-004", "Foam Roller", "High density foam roller for muscle recovery.", "Fitness", 19.99, 30, 8, 20, "Zone C", "C-04"),
        ("FIT-RT-005", "Resistance Band Set", "Set of 5 stackable exercise bands with handles.", "Fitness", 22.99, 65, 15, 50, "Zone C", "C-05"),
    ]
    cursor.executemany('''
        INSERT INTO products (sku, name, description, category, price, quantity, threshold, reorder_qty, zone, shelf)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', initial_products)
    db.commit()

# --- HELPER FUNCTIONS ---

def log_bottleneck_stage(db, order_id, new_stage):
    cursor = db.cursor()
    now = datetime.now().isoformat()
    # 1. Close current stage log if any
    cursor.execute('''
        UPDATE bottleneck_logs
        SET exited_at = ?
        WHERE order_id = ? AND exited_at IS NULL
    ''', (now, order_id))
    # 2. Open new stage log
    cursor.execute('''
        INSERT INTO bottleneck_logs (order_id, stage, entered_at)
        VALUES (?, ?, ?)
    ''', (order_id, new_stage, now))

def log_inventory_change(db, product_id, change_type, quantity, prev_qty, new_qty, notes=""):
    cursor = db.cursor()
    cursor.execute('''
        INSERT INTO inventory_logs (product_id, change_type, quantity, previous_qty, new_qty, notes)
        VALUES (?, ?, ?, ?, ?, ?)
    ''', (product_id, change_type, quantity, prev_qty, new_qty, notes))

def run_allocation_engine(db, order_id):
    """
    Core stock allocation algorithm.
    Tries to allocate stock for a specific order.
    Returns: (success, exception_details)
    """
    cursor = db.cursor()
    
    # Get order info
    cursor.execute("SELECT id, order_number, priority, status FROM orders WHERE id = ?", (order_id,))
    order = cursor.fetchone()
    if not order:
        return False, "Order not found"
        
    # Only allocate if Pending
    if order['status'] != 'Pending':
        return True, "Order already allocated or processed"
        
    # Get order items
    cursor.execute('''
        SELECT oi.id, oi.product_id, oi.quantity, oi.allocated_qty, p.name, p.quantity as physical_stock, p.allocated_qty as total_allocated
        FROM order_items oi
        JOIN products p ON oi.product_id = p.id
        WHERE oi.order_id = ?
    ''', (order_id,))
    items = cursor.fetchall()
    
    all_allocated = True
    shortage_items = []
    
    for item in items:
        needed = item['quantity'] - item['allocated_qty']
        if needed <= 0:
            continue
            
        available_stock = item['physical_stock'] - item['total_allocated']
        
        if available_stock >= needed:
            # We have enough stock directly available
            new_item_allocated = item['allocated_qty'] + needed
            new_prod_allocated = item['total_allocated'] + needed
            
            cursor.execute("UPDATE order_items SET allocated_qty = ?, status = 'Allocated' WHERE id = ?", (new_item_allocated, item['id']))
            cursor.execute("UPDATE products SET allocated_qty = ? WHERE id = ?", (new_prod_allocated, item['product_id']))
            log_inventory_change(db, item['product_id'], 'Allocation', needed, item['physical_stock'], item['physical_stock'], f"Allocated for Order {order['order_number']}")
        else:
            # Shortage occurred!
            all_allocated = False
            # Allocate whatever is left in stock first
            if available_stock > 0:
                new_item_allocated = item['allocated_qty'] + available_stock
                new_prod_allocated = item['total_allocated'] + available_stock
                cursor.execute("UPDATE order_items SET allocated_qty = ? WHERE id = ?", (new_item_allocated, item['id']))
                cursor.execute("UPDATE products SET allocated_qty = ? WHERE id = ?", (new_prod_allocated, item['product_id']))
                log_inventory_change(db, item['product_id'], 'Allocation', available_stock, item['physical_stock'], item['physical_stock'], f"Partial allocation for Order {order['order_number']}")
                needed -= available_stock
                
            shortage_items.append({
                'item_id': item['id'],
                'product_id': item['product_id'],
                'name': item['name'],
                'missing_qty': needed,
                'available_stock': available_stock
            })
            
    if all_allocated:
        cursor.execute("UPDATE orders SET status = 'Allocated' WHERE id = ?", (order_id,))
        log_bottleneck_stage(db, order_id, 'Allocated')
        db.commit()
        return True, None
    else:
        # If order is Urgent or Express, suggest reallocation options
        db.commit()
        return False, shortage_items

# --- PAGES ---

@app.route('/')
def route_dashboard():
    return render_template('dashboard.html')

@app.route('/ecommerce')
def route_ecommerce():
    return render_template('ecommerce.html')

@app.route('/orders')
def route_orders():
    return render_template('orders.html')

@app.route('/fulfillment')
def route_fulfillment():
    return render_template('fulfillment.html')

@app.route('/inventory')
def route_inventory():
    return render_template('inventory.html')

@app.route('/analytics')
def route_analytics():
    return render_template('analytics.html')

# --- API ENDPOINTS ---

# 1. PRODUCTS & INVENTORY

@app.route('/api/products', methods=['GET'])
def api_get_products():
    db = get_db()
    cursor = db.cursor()
    cursor.execute("SELECT *, (quantity - allocated_qty) as available_qty FROM products ORDER BY name ASC")
    products = [dict(row) for row in cursor.fetchall()]
    return jsonify(products)

@app.route('/api/products/reorder', methods=['POST'])
def api_reorder_product():
    data = request.get_json() or {}
    product_id = data.get('product_id')
    qty = data.get('quantity')
    
    if not product_id or not qty or int(qty) <= 0:
        return jsonify({'success': False, 'message': 'Invalid parameters'}), 400
        
    db = get_db()
    cursor = db.cursor()
    cursor.execute("SELECT quantity, name FROM products WHERE id = ?", (product_id,))
    prod = cursor.fetchone()
    if not prod:
        return jsonify({'success': False, 'message': 'Product not found'}), 404
        
    prev_qty = prod['quantity']
    new_qty = prev_qty + int(qty)
    
    cursor.execute("UPDATE products SET quantity = ? WHERE id = ?", (new_qty, product_id))
    log_inventory_change(db, product_id, 'Stock In', int(qty), prev_qty, new_qty, f"Restocked via reorder panel")
    db.commit()
    
    # Once stock increases, trigger auto-allocation on all Pending orders (FIFO by order_date)
    cursor.execute("SELECT id FROM orders WHERE status = 'Pending' ORDER BY priority = 'Urgent' DESC, priority = 'Express' DESC, order_date ASC")
    pending_orders = cursor.fetchall()
    for po in pending_orders:
        run_allocation_engine(db, po['id'])
        
    return jsonify({'success': True, 'message': f"Successfully restocked {qty} units of {prod['name']}."})

@app.route('/api/products/report-damage', methods=['POST'])
def api_report_damage():
    data = request.get_json() or {}
    product_id = data.get('product_id')
    qty = int(data.get('quantity', 0))
    notes = data.get('notes', '')
    order_id = data.get('order_id') # optional, if reported during picking
    
    if not product_id or qty <= 0:
        return jsonify({'success': False, 'message': 'Invalid parameters'}), 400
        
    db = get_db()
    cursor = db.cursor()
    
    cursor.execute("SELECT quantity, name, allocated_qty FROM products WHERE id = ?", (product_id,))
    prod = cursor.fetchone()
    if not prod:
        return jsonify({'success': False, 'message': 'Product not found'}), 404
        
    prev_qty = prod['quantity']
    if prev_qty < qty:
        return jsonify({'success': False, 'message': f"Cannot report more damages ({qty}) than physical stock ({prev_qty})"}), 400
        
    # Deallocate damages from product's allocated qty if we're in the picking cycle
    new_allocated = prod['allocated_qty']
    if order_id:
        # Check how many was allocated to this order's item
        cursor.execute("SELECT id, allocated_qty FROM order_items WHERE order_id = ? AND product_id = ?", (order_id, product_id))
        oi = cursor.fetchone()
        if oi:
            # Reduce allocated qty on order item and overall product
            reduction = min(qty, oi['allocated_qty'])
            new_item_allocated = oi['allocated_qty'] - reduction
            new_allocated = max(0, prod['allocated_qty'] - reduction)
            
            cursor.execute("UPDATE order_items SET allocated_qty = ?, status = 'Damaged' WHERE id = ?", (new_item_allocated, oi['id']))
            # Roll back order status to Pending to trigger reallocation exception
            cursor.execute("UPDATE orders SET status = 'Pending' WHERE id = ?", (order_id,))
            log_bottleneck_stage(db, order_id, 'Pending')
            
    # Reduce physical quantity
    new_qty = prev_qty - qty
    # Ensure allocated quantity doesn't exceed physical stock
    if new_allocated > new_qty:
        new_allocated = new_qty
        
    cursor.execute("UPDATE products SET quantity = ?, allocated_qty = ? WHERE id = ?", (new_qty, new_allocated, product_id))
    
    # Write damage record
    cursor.execute('''
        INSERT INTO damaged_items (product_id, order_id, quantity, status, notes)
        VALUES (?, ?, ?, 'Reported', ?)
    ''', (product_id, order_id, qty, notes))
    
    log_inventory_change(db, product_id, 'Damage', qty, prev_qty, new_qty, f"Damaged items: {notes}")
    db.commit()
    
    return jsonify({'success': True, 'message': f"Reported {qty} damaged units of {prod['name']}."})

@app.route('/api/inventory/logs', methods=['GET'])
def api_get_inventory_logs():
    db = get_db()
    cursor = db.cursor()
    cursor.execute('''
        SELECT il.*, p.name as product_name, p.sku as product_sku
        FROM inventory_logs il
        JOIN products p ON il.product_id = p.id
        ORDER BY il.timestamp DESC LIMIT 100
    ''')
    logs = [dict(row) for row in cursor.fetchall()]
    return jsonify(logs)

# 2. ORDERS & FULFILLMENT

@app.route('/api/orders', methods=['GET'])
def api_get_orders():
    status_filter = request.args.get('status')
    db = get_db()
    cursor = db.cursor()
    
    query = '''
        SELECT o.*, 
               (SELECT SUM(quantity) FROM order_items WHERE order_id = o.id) as total_items,
               (SELECT SUM(allocated_qty) FROM order_items WHERE order_id = o.id) as allocated_items
        FROM orders o
    '''
    params = []
    if status_filter:
        query += " WHERE o.status = ?"
        params.append(status_filter)
    query += " ORDER BY o.priority = 'Urgent' DESC, o.priority = 'Express' DESC, o.order_date DESC"
    
    cursor.execute(query, params)
    orders = []
    for r in cursor.fetchall():
        ord_dict = dict(r)
        # Fetch items for this order
        cursor.execute('''
            SELECT oi.*, p.name, p.sku, p.zone, p.shelf, (p.quantity - p.allocated_qty) as stock_available
            FROM order_items oi
            JOIN products p ON oi.product_id = p.id
            WHERE oi.order_id = ?
        ''', (ord_dict['id'],))
        ord_dict['items'] = [dict(item) for item in cursor.fetchall()]
        orders.append(ord_dict)
        
    return jsonify(orders)

@app.route('/api/orders', methods=['POST'])
def api_create_order():
    data = request.get_json() or {}
    customer = data.get('customer_name')
    priority = data.get('priority', 'Normal')
    items = data.get('items', []) # List of {product_id, quantity}
    notes = data.get('notes', '')
    
    if not customer or not items:
        return jsonify({'success': False, 'message': 'Missing order details'}), 400
        
    db = get_db()
    cursor = db.cursor()
    
    # Generate unique order number
    rand_num = random.randint(100000, 999999)
    order_num = f"ORD-{datetime.now().strftime('%y%m%d')}-{rand_num}"
    
    try:
        # Create order record
        cursor.execute('''
            INSERT INTO orders (order_number, customer_name, status, priority, notes)
            VALUES (?, ?, 'Pending', ?, ?)
        ''', (order_num, customer, priority, notes))
        order_id = cursor.lastrowid
        
        # Insert items
        for item in items:
            cursor.execute('''
                INSERT INTO order_items (order_id, product_id, quantity, allocated_qty, status)
                VALUES (?, ?, ?, 0, 'Pending')
            ''', (order_id, item['product_id'], item['quantity'],))
            
        log_bottleneck_stage(db, order_id, 'Pending')
        db.commit()
        
        # Run allocation logic automatically
        success, shortage_items = run_allocation_engine(db, order_id)
        
        return jsonify({
            'success': True,
            'order_id': order_id,
            'order_number': order_num,
            'allocated': success,
            'shortage_items': shortage_items
        })
    except Exception as e:
        db.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/orders/allocate', methods=['POST'])
def api_allocate_order():
    data = request.get_json() or {}
    order_id = data.get('order_id')
    if not order_id:
        return jsonify({'success': False, 'message': 'Missing order_id'}), 400
        
    db = get_db()
    success, shortage_items = run_allocation_engine(db, order_id)
    return jsonify({
        'success': success,
        'shortage_items': shortage_items
    })

# THE COMPETITIVE TWIST: DECISION-MAKING & REALLOCATION
@app.route('/api/orders/<int:order_id>/reallocate', methods=['POST'])
def api_reallocate_stock_for_urgent(order_id):
    """
    Steal stock from Normal priority orders to satisfy this Urgent/Express order.
    """
    db = get_db()
    cursor = db.cursor()
    
    # 1. Verify order details
    cursor.execute("SELECT id, order_number, priority, status FROM orders WHERE id = ?", (order_id,))
    target_order = cursor.fetchone()
    if not target_order:
        return jsonify({'success': False, 'message': 'Order not found'}), 404
        
    if target_order['priority'] not in ('Urgent', 'Express'):
        return jsonify({'success': False, 'message': 'Only Urgent or Express orders can steal stock'}), 400
        
    # Get shortage items
    cursor.execute('''
        SELECT oi.id as item_id, oi.product_id, oi.quantity, oi.allocated_qty, p.name, p.sku
        FROM order_items oi
        JOIN products p ON oi.product_id = p.id
        WHERE oi.order_id = ? AND oi.quantity > oi.allocated_qty
    ''', (order_id,))
    shortages = cursor.fetchall()
    
    if not shortages:
        return jsonify({'success': True, 'message': 'Order already fully allocated'})
        
    reallocation_count = 0
    stolen_log = []
    
    for shortage in shortages:
        product_id = shortage['product_id']
        needed = shortage['quantity'] - shortage['allocated_qty']
        
        # Find candidate normal orders that hold allocated stock for this product
        # Ordered by order_date DESC (take from the latest order first)
        cursor.execute('''
            SELECT oi.id as item_id, oi.order_id, oi.allocated_qty, o.order_number, o.status as order_status
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.id
            WHERE oi.product_id = ? AND oi.allocated_qty > 0 AND o.priority = 'Normal' AND o.status IN ('Pending', 'Allocated', 'Picking')
            ORDER BY o.order_date DESC
        ''', (product_id,))
        normal_items = cursor.fetchall()
        
        for normal_item in normal_items:
            if needed <= 0:
                break
                
            steal_qty = min(needed, normal_item['allocated_qty'])
            
            # Deallocate from Normal order
            new_normal_allocated = normal_item['allocated_qty'] - steal_qty
            cursor.execute("UPDATE order_items SET allocated_qty = ?, status = ? WHERE id = ?", 
                           (new_normal_allocated, 'Pending' if new_normal_allocated == 0 else 'Allocated', normal_item['item_id']))
            
            # If the normal order was "Allocated" or "Picking" and now has shortage, drop its status back to "Pending"
            if normal_item['order_status'] in ('Allocated', 'Picking') and new_normal_allocated < normal_item['allocated_qty']:
                cursor.execute("UPDATE orders SET status = 'Pending' WHERE id = ?", (normal_item['order_id'],))
                log_bottleneck_stage(db, normal_item['order_id'], 'Pending')
                
            # Allocate to Urgent order
            new_target_allocated = shortage['allocated_qty'] + steal_qty
            cursor.execute("UPDATE order_items SET allocated_qty = ?, status = 'Allocated' WHERE id = ?", 
                           (new_target_allocated, shortage['item_id']))
            
            # Log deallocation change in inventory log
            log_inventory_change(db, product_id, 'Deallocation', steal_qty, 0, 0, f"Stolen from Order {normal_item['order_number']} for Urgent Order {target_order['order_number']}")
            
            needed -= steal_qty
            reallocation_count += steal_qty
            stolen_log.append(f"Reallocated {steal_qty} units of {shortage['name']} from Normal Order {normal_item['order_number']}.")
            
    if reallocation_count > 0:
        db.commit()
        # Re-check status of target order
        run_allocation_engine(db, order_id)
        return jsonify({
            'success': True,
            'message': f"Successfully reallocated stock! Details: {', '.join(stolen_log)}"
        })
    else:
        return jsonify({
            'success': False,
            'message': "Could not find any Normal orders with allocated stock to retrieve."
        }), 400

@app.route('/api/orders/<int:order_id>/partial-ship', methods=['POST'])
def api_partial_ship_order(order_id):
    """
    Decision Point: Split the order. Pick and pack the items that are currently allocated,
    and create a new Backordered/Pending order for the missing parts.
    """
    db = get_db()
    cursor = db.cursor()
    
    cursor.execute("SELECT * FROM orders WHERE id = ?", (order_id,))
    order = cursor.fetchone()
    if not order:
        return jsonify({'success': False, 'message': 'Order not found'}), 404
        
    if order['status'] != 'Pending':
        return jsonify({'success': False, 'message': 'Only Pending orders can be split for partial shipping'}), 400
        
    # Get items
    cursor.execute("SELECT * FROM order_items WHERE order_id = ?", (order_id,))
    items = cursor.fetchall()
    
    allocated_items_exist = False
    shortage_items_exist = False
    
    # We will create a backorder with the shortage pieces, and keep the allocated pieces in this order.
    backorder_items = []
    keep_items = []
    
    for item in items:
        if item['allocated_qty'] > 0:
            allocated_items_exist = True
            keep_items.append(item)
            if item['quantity'] > item['allocated_qty']:
                # The item itself is partially allocated.
                # Split item quantity.
                shortage_items_exist = True
                backorder_items.append({
                    'product_id': item['product_id'],
                    'qty': item['quantity'] - item['allocated_qty']
                })
        else:
            shortage_items_exist = True
            backorder_items.append({
                'product_id': item['product_id'],
                'qty': item['quantity']
            })
            
    if not allocated_items_exist:
        return jsonify({'success': False, 'message': 'Cannot partial ship: Zero items are currently allocated.'}), 400
        
    if not shortage_items_exist:
        return jsonify({'success': False, 'message': 'No shortage items. Order is fully allocated.'}), 400
        
    try:
        # 1. Update existing order item quantities to match what is allocated, marking them fully allocated
        for item in keep_items:
            cursor.execute("UPDATE order_items SET quantity = ?, status = 'Allocated' WHERE id = ?", 
                           (item['allocated_qty'], item['id']))
            
        # Delete items that have 0 allocation in the primary order
        cursor.execute("DELETE FROM order_items WHERE order_id = ? AND allocated_qty = 0", (order_id,))
        
        # Mark primary order as fully Allocated
        cursor.execute("UPDATE orders SET status = 'Allocated', notes = ? WHERE id = ?", 
                       (f"{order['notes'] or ''} (Partially split. Backorder created.)".strip(), order_id))
        log_bottleneck_stage(db, order_id, 'Allocated')
        
        # 2. Create the backorder for the remaining pieces
        rand_num = random.randint(100000, 999999)
        backorder_num = f"{order['order_number']}-BO"
        cursor.execute('''
            INSERT INTO orders (order_number, customer_name, status, priority, notes)
            VALUES (?, ?, 'Pending', ?, ?)
        ''', (backorder_num, order['customer_name'], order['priority'], f"Backorder split from {order['order_number']}"))
        backorder_id = cursor.lastrowid
        
        for bo_item in backorder_items:
            cursor.execute('''
                INSERT INTO order_items (order_id, product_id, quantity, allocated_qty, status)
                VALUES (?, ?, ?, 0, 'Pending')
            ''', (backorder_id, bo_item['product_id'], bo_item['qty']))
            
        log_bottleneck_stage(db, backorder_id, 'Pending')
        db.commit()
        
        # Run allocation for the backorder (it will check if any new stock came in)
        run_allocation_engine(db, backorder_id)
        
        return jsonify({
            'success': True,
            'message': f"Split Order! Handled allocated items in {order['order_number']}. Created Backorder {backorder_num} for remaining items."
        })
    except Exception as e:
        db.rollback()
        return jsonify({'success': False, 'message': str(e)}), 500

@app.route('/api/orders/<int:order_id>/update-status', methods=['POST'])
def api_update_order_status(order_id):
    data = request.get_json() or {}
    new_status = data.get('status')
    
    if not new_status:
        return jsonify({'success': False, 'message': 'Missing status'}), 400
        
    db = get_db()
    cursor = db.cursor()
    
    cursor.execute("SELECT status, order_number FROM orders WHERE id = ?", (order_id,))
    order = cursor.fetchone()
    if not order:
        return jsonify({'success': False, 'message': 'Order not found'}), 404
        
    old_status = order['status']
    
    # If transitioning to Dispatched, deduct physical stock and clear allocations
    if new_status == 'Dispatched':
        # Get order items
        cursor.execute("SELECT product_id, allocated_qty, quantity FROM order_items WHERE order_id = ?", (order_id,))
        items = cursor.fetchall()
        for item in items:
            cursor.execute("SELECT quantity, allocated_qty, name FROM products WHERE id = ?", (item['product_id'],))
            prod = cursor.fetchone()
            if prod:
                prev_qty = prod['quantity']
                new_qty = max(0, prev_qty - item['allocated_qty'])
                new_allocated = max(0, prod['allocated_qty'] - item['allocated_qty'])
                
                cursor.execute("UPDATE products SET quantity = ?, allocated_qty = ? WHERE id = ?", (new_qty, new_allocated, item['product_id']))
                log_inventory_change(db, item['product_id'], 'Fulfillment', item['allocated_qty'], prev_qty, new_qty, f"Shipped for Order {order['order_number']}")
                
        cursor.execute("UPDATE orders SET status = ?, dispatch_date = ? WHERE id = ?", (new_status, datetime.now().isoformat(), order_id))
    else:
        cursor.execute("UPDATE orders SET status = ? WHERE id = ?", (new_status, order_id))
        
    log_bottleneck_stage(db, order_id, new_status)
    db.commit()
    
    return jsonify({'success': True, 'message': f"Order status updated from {old_status} to {new_status}."})

@app.route('/api/orders/picking-path', methods=['GET'])
def api_get_picking_path():
    """
    Returns items to be picked for active 'Picking' orders, sorted by Zone -> Shelf.
    Optimizes the picker's travel path in the warehouse.
    """
    db = get_db()
    cursor = db.cursor()
    cursor.execute('''
        SELECT oi.id as item_id, oi.quantity, oi.allocated_qty, oi.order_id, 
               o.order_number, o.priority, p.id as product_id, p.name, p.sku, p.zone, p.shelf
        FROM order_items oi
        JOIN orders o ON oi.order_id = o.id
        JOIN products p ON oi.product_id = p.id
        WHERE o.status = 'Picking' AND oi.allocated_qty > 0 AND oi.status != 'Picked'
        ORDER BY p.zone ASC, p.shelf ASC
    ''')
    picking_items = [dict(row) for row in cursor.fetchall()]
    return jsonify(picking_items)

@app.route('/api/orders/mark-picked', methods=['POST'])
def api_mark_item_picked():
    data = request.get_json() or {}
    item_id = data.get('item_id')
    
    if not item_id:
        return jsonify({'success': False, 'message': 'Missing item_id'}), 400
        
    db = get_db()
    cursor = db.cursor()
    cursor.execute("UPDATE order_items SET status = 'Picked' WHERE id = ?", (item_id,))
    db.commit()
    
    return jsonify({'success': True, 'message': 'Item marked as picked.'})

# 3. ANALYTICS & SIMULATION

@app.route('/api/analytics/data', methods=['GET'])
def api_get_analytics_data():
    db = get_db()
    cursor = db.cursor()
    
    # 1. Total KPI Metrics
    cursor.execute("SELECT COUNT(*) FROM orders")
    total_orders = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM orders WHERE status = 'Dispatched'")
    dispatched_orders = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM products WHERE quantity <= threshold")
    low_stock_count = cursor.fetchone()[0]
    
    cursor.execute("SELECT COUNT(*) FROM damaged_items WHERE status = 'Reported'")
    damaged_reported = cursor.fetchone()[0]
    
    # Calculate on-time fulfillment rate
    fulfillment_rate = 100
    if total_orders > 0:
        fulfillment_rate = round((dispatched_orders / total_orders) * 100, 1)
        
    # 2. Stage distribution count
    cursor.execute("SELECT status, COUNT(*) as count FROM orders GROUP BY status")
    stages = {row['status']: row['count'] for row in cursor.fetchall()}
    for s in ['Pending', 'Allocated', 'Picking', 'Packing', 'Quality Check', 'Dispatched']:
        if s not in stages:
            stages[s] = 0
            
    # 3. Average duration in stages
    cursor.execute('''
        SELECT stage, AVG(strftime('%s', exited_at) - strftime('%s', entered_at)) as avg_seconds
        FROM bottleneck_logs
        WHERE exited_at IS NOT NULL
        GROUP BY stage
    ''')
    durations = {row['stage']: round(row['avg_seconds'] or 0, 1) for row in cursor.fetchall()}
    for s in ['Pending', 'Allocated', 'Picking', 'Packing', 'Quality Check']:
        if s not in durations:
            durations[s] = random.randint(15, 60)
            
    # 4. Inventory Category Counts
    cursor.execute("SELECT category, COUNT(*) as count, SUM(quantity) as total_qty FROM products GROUP BY category")
    categories = [dict(row) for row in cursor.fetchall()]
    
    # 5. Recent operations log
    cursor.execute('''
        SELECT il.change_type, il.quantity, il.timestamp, p.name as product_name
        FROM inventory_logs il
        JOIN products p ON il.product_id = p.id
        ORDER BY il.timestamp DESC LIMIT 6
    ''')
    activities = [dict(row) for row in cursor.fetchall()]
    
    return jsonify({
        'kpis': {
            'total_orders': total_orders,
            'dispatched_orders': dispatched_orders,
            'low_stock_count': low_stock_count,
            'damaged_reported': damaged_reported,
            'fulfillment_rate': fulfillment_rate
        },
        'stages': stages,
        'bottleneck_durations': durations,
        'categories': categories,
        'recent_activities': activities
    })

@app.route('/api/system/simulate', methods=['POST'])
def api_simulate_system():
    data = request.get_json() or {}
    action = data.get('action')
    
    db = get_db()
    cursor = db.cursor()
    
    if action == 'seed_orders':
        # Generate 5 random orders
        customer_names = ["Alex Carter", "Sarah Jenkins", "Michael Chang", "Emma Watson", "David Miller", "Sophia Martinez", "James Wilson"]
        priorities = ["Normal", "Normal", "Express", "Urgent"]
        
        cursor.execute("SELECT id FROM products")
        product_ids = [row['id'] for row in cursor.fetchall()]
        
        orders_created = 0
        for _ in range(5):
            cust = random.choice(customer_names)
            pri = random.choice(priorities)
            rand_num = random.randint(100000, 999999)
            order_num = f"ORD-{datetime.now().strftime('%y%m%d')}-{rand_num}"
            
            cursor.execute("INSERT INTO orders (order_number, customer_name, status, priority) VALUES (?, ?, 'Pending', ?)", 
                           (order_num, cust, pri))
            order_id = cursor.lastrowid
            
            # Select 1 to 3 random items
            chosen_prods = random.sample(product_ids, k=random.randint(1, 3))
            for pid in chosen_prods:
                qty = random.randint(1, 4)
                cursor.execute("INSERT INTO order_items (order_id, product_id, quantity, allocated_qty, status) VALUES (?, ?, ?, 0, 'Pending')", 
                               (order_id, pid, qty))
                
            log_bottleneck_stage(db, order_id, 'Pending')
            db.commit()
            
            # Auto-allocate
            run_allocation_engine(db, order_id)
            orders_created += 1
            
        return jsonify({'success': True, 'message': f"Created {orders_created} simulated orders."})
        
    elif action == 'damage_stock':
        # Select a random product and damage 1-3 units
        cursor.execute("SELECT id, name, quantity FROM products WHERE quantity > 3")
        candidates = cursor.fetchall()
        if not candidates:
            return jsonify({'success': False, 'message': 'No products with sufficient stock to damage'}), 400
            
        target = random.choice(candidates)
        qty = random.randint(1, 3)
        prev_qty = target['quantity']
        new_qty = prev_qty - qty
        
        cursor.execute("UPDATE products SET quantity = ? WHERE id = ?", (new_qty, target['id']))
        cursor.execute("INSERT INTO damaged_items (product_id, quantity, status, notes) VALUES (?, ?, 'Reported', 'Spilled/Crushed during transit simulation')", 
                       (target['id'], qty))
        log_inventory_change(db, target['id'], 'Damage', qty, prev_qty, new_qty, "Transit damage simulation")
        db.commit()
        
        return jsonify({'success': True, 'message': f"Damaged {qty} units of {target['name']} during simulation."})
        
    elif action == 'reset_db':
        # Clear specific tables to start fresh
        cursor.execute("DELETE FROM bottleneck_logs")
        cursor.execute("DELETE FROM inventory_logs")
        cursor.execute("DELETE FROM damaged_items")
        cursor.execute("DELETE FROM order_items")
        cursor.execute("DELETE FROM orders")
        cursor.execute("DELETE FROM products")
        seed_data(db)
        db.commit()
        return jsonify({'success': True, 'message': 'System database has been reset.'})
        
    return jsonify({'success': False, 'message': 'Unknown simulation action'}), 400

if __name__ == '__main__':
    init_db()
    app.run(debug=True, host='127.0.0.1', port=5000)
