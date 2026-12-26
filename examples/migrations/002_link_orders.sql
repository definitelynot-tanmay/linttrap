alter table users add column nickname text;
update users set nickname = split_part(email, '@', 1);

alter table orders add constraint orders_user foreign key (user_id) references users (id);
create index on orders (user_id);
