-- ELT SQL transforms: staging_sales -> dimensions -> orders -> line_items
-- Statements run in order inside etl/load.py.

INSERT INTO dim_outlet (outlet_id, outlet_name)
SELECT ROW_NUMBER() OVER (ORDER BY outlet_name) AS outlet_id, outlet_name
FROM (SELECT DISTINCT TRIM(Outlet_Name) AS outlet_name FROM staging_sales) t;

INSERT INTO dim_group (group_id, group_name)
SELECT ROW_NUMBER() OVER (ORDER BY group_name) AS group_id, group_name
FROM (SELECT DISTINCT TRIM(`Group`) AS group_name FROM staging_sales) t;

INSERT INTO dim_order_type (order_type_id, name)
SELECT ROW_NUMBER() OVER (ORDER BY name) AS order_type_id, name
FROM (SELECT DISTINCT TRIM(Order_Type) AS name FROM staging_sales) t;

INSERT INTO dim_settlement (settlement_id, name)
SELECT ROW_NUMBER() OVER (ORDER BY name) AS settlement_id, name
FROM (SELECT DISTINCT TRIM(Settlement) AS name FROM staging_sales) t;

INSERT INTO dim_item (item_id, item_name, group_id, list_price)
SELECT
  ROW_NUMBER() OVER (ORDER BY t.item_name) AS item_id,
  t.item_name,
  g.group_id,
  t.list_price
FROM (
  SELECT DISTINCT
    TRIM(Item) AS item_name,
    TRIM(`Group`) AS group_name,
    CAST(Price AS DECIMAL(8,2)) AS list_price
  FROM staging_sales
) t
JOIN dim_group g ON g.group_name = t.group_name;

INSERT INTO orders (
  bill_no,
  outlet_id,
  order_datetime,
  order_date,
  order_hour,
  order_dow,
  order_type_id,
  settlement_id,
  line_count,
  total_qty,
  bill_total
)
SELECT
  s.BillNo AS bill_no,
  MIN(o.outlet_id) AS outlet_id,
  MIN(STR_TO_DATE(TRIM(s.Order_Datetime), '%Y-%m-%d %H:%i:%s')) AS order_datetime,
  DATE(MIN(STR_TO_DATE(TRIM(s.Order_Datetime), '%Y-%m-%d %H:%i:%s'))) AS order_date,
  HOUR(MIN(STR_TO_DATE(TRIM(s.Order_Datetime), '%Y-%m-%d %H:%i:%s'))) AS order_hour,
  WEEKDAY(MIN(STR_TO_DATE(TRIM(s.Order_Datetime), '%Y-%m-%d %H:%i:%s'))) AS order_dow,
  MIN(ot.order_type_id) AS order_type_id,
  MIN(st.settlement_id) AS settlement_id,
  COUNT(*) AS line_count,
  SUM(s.Quantity) AS total_qty,
  SUM(CAST(s.Price AS DECIMAL(10,2)) * s.Quantity) AS bill_total
FROM staging_sales s
JOIN dim_outlet o ON o.outlet_name = TRIM(s.Outlet_Name)
JOIN dim_order_type ot ON ot.name = TRIM(s.Order_Type)
JOIN dim_settlement st ON st.name = TRIM(s.Settlement)
GROUP BY s.BillNo;

INSERT INTO line_items (
  bill_no,
  order_datetime,
  order_date,
  outlet_id,
  order_type_id,
  settlement_id,
  group_id,
  item_id,
  price,
  quantity,
  line_revenue
)
SELECT
  s.BillNo AS bill_no,
  STR_TO_DATE(TRIM(s.Order_Datetime), '%Y-%m-%d %H:%i:%s') AS order_datetime,
  DATE(STR_TO_DATE(TRIM(s.Order_Datetime), '%Y-%m-%d %H:%i:%s')) AS order_date,
  o.outlet_id,
  ot.order_type_id,
  st.settlement_id,
  g.group_id,
  i.item_id,
  CAST(s.Price AS DECIMAL(8,2)) AS price,
  s.Quantity AS quantity,
  CAST(s.Price AS DECIMAL(10,2)) * s.Quantity AS line_revenue
FROM staging_sales s
JOIN dim_outlet o ON o.outlet_name = TRIM(s.Outlet_Name)
JOIN dim_order_type ot ON ot.name = TRIM(s.Order_Type)
JOIN dim_settlement st ON st.name = TRIM(s.Settlement)
JOIN dim_group g ON g.group_name = TRIM(s.`Group`)
JOIN dim_item i ON i.item_name = TRIM(s.Item);
