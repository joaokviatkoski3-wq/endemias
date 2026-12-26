-- Preserva a ficha e as orientações da devolução no histórico administrativo.
INSERT INTO formularios_edicoes (id_formulario, usuario_id, alterado_em, alteracoes_json)
SELECT id_formulario, COALESCE(revisado_por_usuario_id, usuario_id, 0),
       COALESCE(revisado_em, enviado_em, criado_em),
       json_build_object('devolucao_anterior', json_build_object(
           'motivo', motivo_devolucao, 'revisor_id', revisado_por_usuario_id,
           'revisor_nome', revisado_por_nome, 'revisado_em', revisado_em))::text
FROM formularios
WHERE status = 'devolvido';

UPDATE formularios SET status = 'em_revisao' WHERE status = 'devolvido';
