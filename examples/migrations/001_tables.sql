create table users (id bigserial primary key, email text not null);
create table orders (id bigserial primary key, user_id bigint not null, status text not null check (status in ('new', 'paid')));
