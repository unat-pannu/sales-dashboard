-- Burger Town Sales Analytics — MariaDB / MySQL 8 compatible schema
-- Secondary indexes live in etl/indexes.sql and are applied after transforms.

DROP TABLE IF EXISTS agg_daily_group;
DROP TABLE IF EXISTS agg_daily;
DROP TABLE IF EXISTS line_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS dim_item;
DROP TABLE IF EXISTS dim_settlement;
DROP TABLE IF EXISTS dim_order_type;
DROP TABLE IF EXISTS dim_group;
DROP TABLE IF EXISTS dim_outlet;
DROP TABLE IF EXISTS staging_sales;

-- Raw staging table (same columns as sales_clean.csv; NO keys, NO indexes)
CREATE TABLE staging_sales (
  BillNo INT UNSIGNED NOT NULL,
  Outlet_Name VARCHAR(50) NOT NULL,
  Order_Datetime VARCHAR(25) NOT NULL,
  `Group` VARCHAR(30) NOT NULL,
  Order_Type VARCHAR(20) NOT NULL,
  Item VARCHAR(80) NOT NULL,
  Price INT UNSIGNED NOT NULL,
  Quantity INT UNSIGNED NOT NULL,
  Settlement VARCHAR(30) NOT NULL,
  Brand VARCHAR(30) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE dim_outlet (
  outlet_id TINYINT UNSIGNED PRIMARY KEY,
  outlet_name VARCHAR(50) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE dim_group (
  group_id TINYINT UNSIGNED PRIMARY KEY,
  group_name VARCHAR(30) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE dim_order_type (
  order_type_id TINYINT UNSIGNED PRIMARY KEY,
  name VARCHAR(20) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE dim_settlement (
  settlement_id TINYINT UNSIGNED PRIMARY KEY,
  name VARCHAR(30) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE dim_item (
  item_id SMALLINT UNSIGNED PRIMARY KEY,
  item_name VARCHAR(80) NOT NULL UNIQUE,
  group_id TINYINT UNSIGNED NOT NULL,
  list_price DECIMAL(8,2) NOT NULL
  -- Optional FK: remove the line below if the target host disallows foreign keys
  , CONSTRAINT fk_dim_item_group FOREIGN KEY (group_id) REFERENCES dim_group(group_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE orders (
  bill_no INT UNSIGNED PRIMARY KEY,
  outlet_id TINYINT UNSIGNED NOT NULL,
  order_datetime DATETIME NOT NULL,
  order_date DATE NOT NULL,
  order_hour TINYINT UNSIGNED NOT NULL,
  order_dow TINYINT UNSIGNED NOT NULL,
  order_type_id TINYINT UNSIGNED NOT NULL,
  settlement_id TINYINT UNSIGNED NOT NULL,
  line_count TINYINT UNSIGNED NOT NULL,
  total_qty SMALLINT UNSIGNED NOT NULL,
  bill_total DECIMAL(10,2) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE line_items (
  line_id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  bill_no INT UNSIGNED NOT NULL,
  order_datetime DATETIME NOT NULL,
  order_date DATE NOT NULL,
  outlet_id TINYINT UNSIGNED NOT NULL,
  order_type_id TINYINT UNSIGNED NOT NULL,
  settlement_id TINYINT UNSIGNED NOT NULL,
  group_id TINYINT UNSIGNED NOT NULL,
  item_id SMALLINT UNSIGNED NOT NULL,
  price DECIMAL(8,2) NOT NULL,
  quantity TINYINT UNSIGNED NOT NULL,
  line_revenue DECIMAL(10,2) NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Order-level rollup (additive across dimensions; each bill has one value per dimension)
CREATE TABLE agg_daily (
  order_date DATE NOT NULL,
  outlet_id TINYINT UNSIGNED NOT NULL,
  order_type_id TINYINT UNSIGNED NOT NULL,
  settlement_id TINYINT UNSIGNED NOT NULL,
  orders INT UNSIGNED NOT NULL,
  revenue DECIMAL(14,2) NOT NULL,
  qty INT UNSIGNED NOT NULL,
  `lines` INT UNSIGNED NOT NULL,
  PRIMARY KEY (order_date, outlet_id, order_type_id, settlement_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Line-level rollup (revenue/qty only; never sum orders from this table)
CREATE TABLE agg_daily_group (
  order_date DATE NOT NULL,
  outlet_id TINYINT UNSIGNED NOT NULL,
  order_type_id TINYINT UNSIGNED NOT NULL,
  settlement_id TINYINT UNSIGNED NOT NULL,
  group_id TINYINT UNSIGNED NOT NULL,
  revenue DECIMAL(14,2) NOT NULL,
  qty INT UNSIGNED NOT NULL,
  `lines` INT UNSIGNED NOT NULL,
  PRIMARY KEY (order_date, outlet_id, order_type_id, settlement_id, group_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
