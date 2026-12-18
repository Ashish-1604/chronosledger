-- Payment-method breakdown from silver payments, exposed as a view.
CREATE OR REPLACE VIEW chronosledger.v_payment_method_breakdown AS
SELECT payment_type,
       COUNT(*)                     AS transactions,
       ROUND(SUM(payment_value), 2) AS total_payment_value,
       ROUND(AVG(payment_value), 2) AS avg_payment_value
FROM chronosledger.silver_payments
GROUP BY payment_type;
