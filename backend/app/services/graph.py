import os
from neo4j import GraphDatabase
from dotenv import load_dotenv

load_dotenv()  # 从 backend/.env 加载

class Neo4jOps:
    def __init__(self):
        uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
        user = os.getenv("NEO4J_USER", "neo4j")
        password = os.getenv("NEO4J_PASSWORD", "neo4j")
        self.driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self):
        self.driver.close()

    # 以下三个方法（create_fault, create_cause, create_solution）可能不再使用，
    # 但为了兼容性，将它们改为中文标签。如果确认无用，可以删除。
    def create_fault(self, fault_name, description):
        with self.driver.session() as session:
            result = session.run(
                "CREATE (f:故障现象 {name: $name, description: $description}) RETURN f",
                name=fault_name, description=description
            )
            return result.single()[0]

    def create_cause(self, cause_name, description):
        with self.driver.session() as session:
            result = session.run(
                "CREATE (c:故障原因 {name: $name, description: $description}) RETURN c",
                name=cause_name, description=description
            )
            return result.single()[0]

    def create_solution(self, solution_name, steps):
        steps_str = "; ".join(steps)
        with self.driver.session() as session:
            result = session.run(
                "CREATE (s:处理方式 {name: $name, steps: $steps}) RETURN s",
                name=solution_name, steps=steps_str
            )
            return result.single()[0]

    def create_relationship(self, from_element_id, rel_type, to_element_id):
        with self.driver.session() as session:
            session.run(
                "MATCH (a) WHERE elementId(a) = $from_id "
                "MATCH (b) WHERE elementId(b) = $to_id "
                "MERGE (a)-[r:" + rel_type + "]->(b) RETURN r",
                from_id=from_element_id, to_id=to_element_id
            )

    # 注意：此方法使用中文标签
    def get_causes_by_fault(self, fault_name):
        with self.driver.session() as session:
            result = session.run(
                "MATCH (f:故障现象 {name: $name})-[:HAS_CAUSE]->(c:故障原因) RETURN c",
                name=fault_name
            )
            return [record["c"] for record in result]

    def create_from_extraction(self, extraction: dict):
        """
        根据抽取结果创建图谱，节点标签统一为中文：
            Device -> 设备
            Part   -> 部件
            Fault  -> 故障现象
            Cause  -> 故障原因
            Solution -> 处理方式
        """
        type_mapping = {
            "Device": "设备",
            "Part": "部件",
            "Fault": "故障现象",
            "Cause": "故障原因",
            "Solution": "处理方式",
            "ErrorCode": "故障代码"
        }

        entity_map = {}
        brand = extraction.get("brand", "")

        # 1. 创建所有实体节点
        for entity in extraction.get("entities", []):
            ent_type_en = entity["type"]
            ent_type_cn = type_mapping.get(ent_type_en, ent_type_en)
            name = entity["name"]
            props = entity.get("properties", {})

            # 如果是故障现象且有品牌信息，注入 brand 属性
            if ent_type_en == "Fault" and brand:
                props["brand"] = brand

            with self.driver.session() as session:
                cypher = f"""
                MERGE (n:{ent_type_cn} {{name: $name}})
                SET n += $props
                RETURN elementId(n) as id
                """
                result = session.run(cypher, name=name, props=props)
                element_id = result.single()["id"]
                entity_map[(ent_type_cn, name)] = element_id
                print(f"[DEBUG] 创建/合并节点: {ent_type_cn}, name={name}, id={element_id}")

        # 2. 创建关系
        for rel in extraction.get("relations", []):
            source_name = rel["source"]
            target_name = rel["target"]
            rel_type = rel["relation"]

            source_id = None
            target_id = None
            for (typ, name), eid in entity_map.items():
                if name == source_name:
                    source_id = eid
                if name == target_name:
                    target_id = eid

            if source_id and target_id:
                print(f"[DEBUG] 创建关系: {source_name} -> {rel_type} -> {target_name}")
                self.create_relationship(source_id, rel_type, target_id)
            else:
                print(f"[DEBUG] 跳过关系: 找不到源或目标节点 (源:{source_name}, 目标:{target_name})")

    def find_entities_by_name(self, name: str, entity_type: str = None) -> list:
        """
        根据名称查找节点，支持模糊匹配。
        entity_type 应为中文标签，如 "故障现象"。
        """
        with self.driver.session() as session:
            if entity_type:
                cypher = "MATCH (n:" + entity_type + ") WHERE n.name = $name RETURN n, elementId(n) as id"
            else:
                cypher = "MATCH (n) WHERE n.name = $name RETURN n, elementId(n) as id, labels(n) as types"
            result = session.run(cypher, name=name)
            records = list(result)
            if records:
                return [self._record_to_entity(record) for record in records]

            # 模糊匹配
            if entity_type:
                cypher = "MATCH (n:" + entity_type + ") WHERE toLower(n.name) CONTAINS toLower($name) RETURN n, elementId(n) as id"
            else:
                cypher = "MATCH (n) WHERE toLower(n.name) CONTAINS toLower($name) RETURN n, elementId(n) as id, labels(n) as types"
            result = session.run(cypher, name=name)
            return [self._record_to_entity(record) for record in result]

    def _record_to_entity(self, record):
        node = record["n"]
        entity = {
            "name": node.get("name", ""),
            "type": node.labels[0] if node.labels else "Unknown",
            "properties": dict(node.items()),
            "element_id": record["id"]
        }
        return entity

    def get_fault_by_error_code(self, error_code: str):
        with self.driver.session() as session:
            result = session.run(
                "MATCH (f:故障现象)-[:HAS_ERROR_CODE]->(e:故障代码 {code: $code}) RETURN f",
                code=error_code
            )
            return [record["f"] for record in result]

    def get_fault_info(self, fault_name_or_code: str) -> dict:
        """
        根据故障现象名称或故障代码获取详细信息。
        节点标签使用中文：故障现象、故障原因、处理方式、故障代码。
        """
        with self.driver.session() as session:
            # 1. 先尝试作为故障代码查询
            fault_node = None
            code_node = session.run(
                "MATCH (e:故障代码 {code: $code}) RETURN e",
                code=fault_name_or_code
            ).single()
            if code_node:
                # 通过代码找到关联的故障现象
                fault_node = session.run(
                    "MATCH (f:故障现象)-[:HAS_ERROR_CODE]->(e:故障代码 {code: $code}) RETURN f",
                    code=fault_name_or_code
                ).single()
                if fault_node:
                    fault_node = fault_node["f"]

            # 2. 如果没找到代码关联的故障，再按故障名称精确匹配
            if not fault_node:
                fault_node = session.run(
                    "MATCH (f:故障现象 {name: $name}) RETURN f",
                    name=fault_name_or_code
                ).single()
            # 3. 如果精确匹配失败，模糊匹配故障现象名称
            if not fault_node:
                fuzzy_node = session.run(
                    "MATCH (f:故障现象) WHERE toLower(f.name) CONTAINS toLower($name) RETURN f LIMIT 1",
                    name=fault_name_or_code
                ).single()
                if fuzzy_node:
                    fault_node = fuzzy_node

            if not fault_node:
                return None

            fault = fault_node["f"]

            # 查询原因及其处理方式（关联输出）
            cause_result = session.run(
                "MATCH (f:故障现象 {name: $name})-[:HAS_CAUSE]->(c:故障原因) RETURN c",
                name=fault["name"]
            )
            causes_with_solutions = []
            for record in cause_result:
                c = record["c"]
                cname = c.get("name", "")
                cdesc = c.get("description", "")
                # 查询该原因对应的处理方式
                sol_result = session.run(
                    "MATCH (c:故障原因 {name: $name})-[:HAS_SOLUTION]->(s:处理方式) RETURN s",
                    name=cname
                )
                sols = []
                for sol_record in sol_result:
                    sol_node = sol_record["s"]
                    steps_val = sol_node.get("steps")
                    if steps_val is None:
                        steps = []
                    elif isinstance(steps_val, str):
                        steps = steps_val.split("; ") if steps_val else []
                    elif isinstance(steps_val, list):
                        steps = steps_val
                    else:
                        steps = []
                    sols.append({
                        "name": sol_node.get("name"),
                        "steps": steps,
                        "tools": sol_node.get("tools", [])
                    })
                causes_with_solutions.append({
                    "name": cname,
                    "description": cdesc,
                    "solutions": sols
                })

            # 可选：返回该故障关联的故障代码
            error_codes = []
            code_result = session.run(
                "MATCH (f:故障现象 {name: $name})-[:HAS_ERROR_CODE]->(e:故障代码) RETURN e",
                name=fault["name"]
            )
            for record in code_result:
                e = record["e"]
                error_codes.append({"code": e.get("code"), "description": e.get("description")})

            return {
                "fault": {"name": fault.get("name"), "description": fault.get("description")},
                "causes": causes_with_solutions,
                "error_codes": error_codes,
            }