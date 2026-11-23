"""Pure-Python protobuf descriptor for Valve Deadlock's CMsgHeroBuild message."""

from __future__ import annotations

from functools import lru_cache
from google.protobuf import descriptor_pb2, descriptor_pool, message_factory


@lru_cache(maxsize=1)
def get_cmsg_hero_build_class():
    """Construct and cache the protobuf message class for CMsgHeroBuild."""
    field_proto = descriptor_pb2.FieldDescriptorProto
    opt = field_proto.LABEL_OPTIONAL
    rep = field_proto.LABEL_REPEATED

    def add_field(msg, name: str, num: int, ftype: int, label: int = opt, type_name: str | None = None) -> None:
        field = msg.field.add()
        field.name = name
        field.number = num
        field.type = ftype
        field.label = label
        if type_name:
            field.type_name = type_name

    fdp = descriptor_pb2.FileDescriptorProto()
    fdp.name = "citadel_gcmessages_common.proto"
    fdp.syntax = "proto2"

    top = fdp.message_type.add()
    top.name = "CMsgHeroBuild"
    add_field(top, "hero_build_id", 1, field_proto.TYPE_UINT32)
    add_field(top, "hero_id", 2, field_proto.TYPE_UINT32)
    add_field(top, "author_account_id", 3, field_proto.TYPE_UINT32)
    add_field(top, "last_updated_timestamp", 4, field_proto.TYPE_UINT32)
    add_field(top, "name", 5, field_proto.TYPE_STRING)
    add_field(top, "description", 6, field_proto.TYPE_STRING)
    add_field(top, "language", 7, field_proto.TYPE_UINT32)
    add_field(top, "version", 8, field_proto.TYPE_UINT32)
    add_field(top, "origin_build_id", 9, field_proto.TYPE_UINT32)
    add_field(top, "details", 10, field_proto.TYPE_MESSAGE, opt, ".CMsgHeroBuild.Details_V0")
    add_field(top, "tags", 11, field_proto.TYPE_UINT32, rep)
    add_field(top, "development_build", 12, field_proto.TYPE_BOOL)
    add_field(top, "publish_timestamp", 13, field_proto.TYPE_UINT32)

    bme = top.nested_type.add()
    bme.name = "BuildModEntry"
    add_field(bme, "ability_id", 1, field_proto.TYPE_UINT32)
    add_field(bme, "annotation", 2, field_proto.TYPE_STRING)
    add_field(bme, "required_flex_slots", 3, field_proto.TYPE_UINT32)
    add_field(bme, "sell_priority", 4, field_proto.TYPE_UINT32)
    add_field(bme, "imbue_target_ability_id", 5, field_proto.TYPE_UINT32)

    bmc = top.nested_type.add()
    bmc.name = "BuildModCategory"
    add_field(bmc, "mods", 1, field_proto.TYPE_MESSAGE, rep, ".CMsgHeroBuild.BuildModEntry")
    add_field(bmc, "name", 2, field_proto.TYPE_STRING)
    add_field(bmc, "description", 3, field_proto.TYPE_STRING)
    add_field(bmc, "width", 4, field_proto.TYPE_FLOAT)
    add_field(bmc, "height", 5, field_proto.TYPE_FLOAT)
    add_field(bmc, "optional", 6, field_proto.TYPE_BOOL)

    cc = top.nested_type.add()
    cc.name = "CurrencyChange"
    add_field(cc, "ability_id", 1, field_proto.TYPE_UINT32)
    add_field(cc, "currency_type", 2, field_proto.TYPE_INT32)
    add_field(cc, "delta", 3, field_proto.TYPE_INT32)
    add_field(cc, "annotation", 4, field_proto.TYPE_STRING)

    ao = top.nested_type.add()
    ao.name = "AbilityOrder"
    add_field(ao, "currency_changes", 1, field_proto.TYPE_MESSAGE, rep, ".CMsgHeroBuild.CurrencyChange")

    det = top.nested_type.add()
    det.name = "Details_V0"
    add_field(det, "mod_categories", 1, field_proto.TYPE_MESSAGE, rep, ".CMsgHeroBuild.BuildModCategory")
    add_field(det, "ability_order", 2, field_proto.TYPE_MESSAGE, opt, ".CMsgHeroBuild.AbilityOrder")

    pool = descriptor_pool.DescriptorPool()
    file_desc = pool.Add(fdp)
    return message_factory.GetMessageClass(file_desc.message_types_by_name["CMsgHeroBuild"])
