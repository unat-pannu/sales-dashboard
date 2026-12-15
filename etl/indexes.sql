-- Secondary indexes applied after bulk load (verify usage with EXPLAIN)

CREATE INDEX ix_orders_date_outlet ON orders (order_date, outlet_id, order_type_id, settlement_id);
CREATE INDEX ix_orders_outlet_date ON orders (outlet_id, order_date);
CREATE INDEX ix_orders_heat        ON orders (order_date, order_dow, order_hour);
CREATE INDEX ix_li_date_group      ON line_items (order_date, group_id, outlet_id);
CREATE INDEX ix_li_date_item       ON line_items (order_date, item_id);
CREATE INDEX ix_li_bill            ON line_items (bill_no);
