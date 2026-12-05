select
    order_id,
    customer_id,
    order_date,
    cast(strftime(order_date, '%Y%m%d') as integer) as date_key,
    status,
    amount
from {{ ref('stg_orders') }}
