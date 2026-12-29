// Static column names, shared by the offline converter and the isolated import endpoint.
export const layout={
  profiles:'player code name avatar created blocked',
  rooms:'id white black mode seconds increment created result version state rated elo_seq',
  friendships:'id a b sender accepted',
  solved:'player puzzle created',
  runs:'id player mode duration created finished score version state',
  medals:'player key created',
  analysis:'room ply data',
  subscribers:'chat_id enabled name username blocked updated',
  broadcasts:'id body created status',
  deliveries:'campaign chat status updated detail',
  legacy:'key data',
};
export const keys=Object.keys(layout);
