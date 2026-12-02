from __future__ import annotations

import argparse
import hashlib
import sqlite3
import struct
from contextlib import closing
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import TypedDict

from app.rag.schema import SIGNATURE_V1, TABLES_V1, TRIGGERS
from tests.retrieval.support import ROWS, create_database, oracle_spec, save_json


@dataclass(frozen=True, slots=True)
class Document:
    key: str
    relative_path: str
    text: str


@dataclass(frozen=True, slots=True)
class Question:
    query_id: str
    query: str
    category: str
    split: str
    relevant_documents: tuple[str, ...]


class FixtureDefinition(TypedDict):
    origin: str
    label_source: str
    raw: str
    directories_file: str
    database: str
    documents: list[dict]
    questions: list[dict]


DOCUMENTS = (
    Document("fan", "raw/product/fan.txt", "伺服驱动器过热维护。机柜温度过高、散热风扇停转或通风口堵塞会引发电机过热保护。处理时先切断电源，检查风扇是否损坏，清理散热片灰尘，保持进出风通畅，再确认负载是否超过额定值。"),
    Document("p535", "raw/product/p535.txt", "本测试手册规定：P5-35 是电机热保护阈值，数值范围为 40 到 90，默认值为 75。P5-35 用于过热保护，不用于切换旋转方向。修改后保存并重新上电才会生效。"),
    Document("p5350", "raw/product/p5350.txt", "本测试手册规定：P5-350 是速度环滤波参数，范围为 1 到 16，默认值为 4。P5-350 与 P5-35 是两个独立编号，不能互换。"),
    Document("p536", "external/service/p536.txt", "本测试手册规定：P5-36 用于选择电机旋转方向。取值 0 表示保持出厂方向，取值 1 表示反转。改变旋转方向前应停止电机并检查机械限位。"),
    Document("encoder", "external/service/encoder.txt", "编码器信号中断可能引发位置反馈报警。排查时检查编码器电缆的屏蔽接地、接头松动以及电源供电，避免信号线与动力电缆平行布置。恢复反馈后执行回零。"),
    Document("network", "external/service/network.txt", "工业网络掉线排查。先查看交换机端口指示灯，检查网线压接和设备地址是否冲突，再核对通讯周期及终端电阻。网络连接与电机热保护是不同的维护项目。"),
    Document("travel", "external/reference/travel.txt", "原创干扰资料：员工出差应保留交通票据和住宿发票，在返程后填写报销单。财务人员审核费用类别、出差日期和审批记录。"),
    Document("garden", "external/reference/garden.txt", "原创干扰资料：盆栽植物需要根据土壤湿度浇水。冬季减少浇水次数，把花盆放在有散射光的位置，避免根系长时间积水。"),
)
QUESTIONS = (
    Question("retrieval-dev-01", "P5-35 的默认值是多少", "parameter", "dev", ("p535",)),
    Question("retrieval-dev-02", "机柜散热风扇停转导致过热保护，应如何排查", "chinese", "dev", ("fan",)),
    Question("retrieval-dev-03", "P5-350 速度环滤波允许的范围是多少", "similar_model", "dev", ("p5350",)),
    Question("retrieval-dev-04", "编码器反馈断开后需要检查哪些接线问题", "chinese", "dev", ("encoder",)),
    Question("retrieval-dev-05", "这套资料有没有火星采矿机器人核聚变反应堆的维护步骤", "no_answer", "dev", ()),
    Question("retrieval-hold-01", "P5-36 为 1 时，电机转动方向如何变化", "parameter", "holdout", ("p536",)),
    Question("retrieval-hold-02", "网络频繁断连时交换机和电缆应该检查什么", "chinese", "holdout", ("network",)),
    Question("retrieval-hold-03", "资料中是否给出了海底潜艇声呐阵列的校准流程", "no_answer", "holdout", ()),
)


def prepare(directory: Path) -> FixtureDefinition:
    directory.mkdir(parents=True, exist_ok=False)
    for document in DOCUMENTS:
        path = directory / document.relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(document.text + "\n", encoding="utf-8")
    omitted = directory / "raw/unselected/do-not-index.txt"
    omitted.parent.mkdir(parents=True)
    omitted.write_text("此文件不在目录清单中，不应进入检索语料。", encoding="utf-8")
    manifest = directory / "directories.txt"
    manifest.write_text("\ufeff# Retrieval test fixture only\nproduct\nproduct\n" +
                        str((directory / "external").resolve()) + "\n", encoding="utf-8")
    description: FixtureDefinition = {"origin": "synthetic", "label_source": "Retrieval test authored document facts; no retrieval-derived labels",
                   "raw": str((directory / "raw").resolve()), "directories_file": str(manifest.resolve()),
                   "database": str((directory / "fixture.db").resolve()),
                   "documents": [asdict(document) for document in DOCUMENTS],
                   "questions": [asdict(question) for question in QUESTIONS]}
    save_json(directory / "fixture-definition.json", description)
    return description


def create_v1_database(directory: Path) -> Path:
    database = create_database(directory, migrated=False)
    spec = oracle_spec(chunk_signature="caller-claims-size1-overlap0")
    with closing(sqlite3.connect(database)) as connection, connection:
        for statement in TABLES_V1 + TRIGGERS:
            connection.execute(statement)
        connection.execute(
            "INSERT INTO rag_state(id,schema_version,schema_signature,active_model_key) VALUES(1,1,?,?)",
            (SIGNATURE_V1, spec.key),
        )
        connection.execute("INSERT INTO rag_models VALUES(?,?)", (spec.key, spec.model_dump_json()))
        connection.executemany(
            "INSERT INTO rag_vectors VALUES(?,?,?,?)",
            ((spec.key, identity, hashlib.sha256(content.encode("utf-8")).hexdigest(),
              struct.pack("<2f", 1.0, 0.0)) for identity, _document, content in ROWS),
        )
        connection.execute("INSERT INTO rag_lexical(rowid,content) SELECT id,content FROM chunks")
        connection.execute(
            "INSERT INTO rag_builds(model_key,source_generation,status,written) VALUES(?,0,'complete',6)",
            (spec.key,),
        )
        connection.execute("UPDATE documents SET title='Previous source generation' WHERE id=1")
        connection.execute(
            "INSERT INTO rag_builds(model_key,source_generation,status,written) VALUES(?,1,'complete',0)",
            (spec.key,),
        )
    return database


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    prepare(arguments.output.resolve())
    print(arguments.output.resolve())


if __name__ == "__main__":
    main()
