-- El puesto ya se enseña aparte (rol): el nombre de recepción queda sin «(recepción)».
update public.technicians set name = 'Marta' where id = 'rec_1' and name = 'Marta (recepción)';
update public.technicians set name = 'Laura' where id = 'rec_tgn' and name = 'Laura (recepción)';
