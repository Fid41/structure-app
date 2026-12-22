"""A project with every record type, for model and project file tests."""

from datetime import UTC, datetime, timedelta, timezone

from engine.codes.bs8110.edition import BS8110Edition
from engine.codes.ec2.settings import CombinationRule, EC2NationalAnnex
from engine.model.drawing_edits import (
    DimensionMove,
    DrawingEdit,
    DrawingNote,
    LabelMove,
    TitleBlock,
    TitleOverrides,
)
from engine.model.elements import Beam, BeamFlange, Column, Foundation, Slab, SoilProfile, Wall
from engine.model.geometry import Grid, GridLine, GridLineRef, Node, Storey
from engine.model.loads import (
    AreaLoad,
    LineLoad,
    LoadCase,
    LoadPreset,
    Loads,
    PointLoad,
    PresetItem,
    WallLoadInputs,
)
from engine.model.project import (
    ElementResult,
    Override,
    Project,
    ProjectMeta,
    ViewSettings,
)
from engine.model.settings import BS8110Settings, Covers, EC2Settings, ProjectSettings

CREATED = datetime(2026, 11, 16, 9, 30, 0, tzinfo=UTC)


def full_project() -> Project:
    """Every element type, every table, non-default settings, awkward floats and text."""
    settings = ProjectSettings(
        name="Four-storey office, Lekki — Block A",
        client="Client Ltd",
        engineer="A. Engineer",
        code="EC2",
        bs8110=BS8110Settings(
            edition=BS8110Edition.ORIGINAL_1997, fcu_MPa=35, fy_MPa=250, exposure="severe"
        ),
        ec2=EC2Settings(
            national_annex=EC2NationalAnnex.CEN,
            combination_rule=CombinationRule.EXPR_6_10AB,
            fck_MPa=32,
            fyk_MPa=460,
            fywk_MPa=500,
            delta_c_dev_mm=5,
            exposure_class="XC3",
        ),
        covers=Covers(slab_mm=20, beam_mm=35, column_mm=45, wall_mm=25, foundation_mm=75),
        bar_mark="H",
    )
    grid = Grid(
        id="G1",
        lines=(
            GridLine(label="A", axis="x", offset_mm=0),
            GridLine(label="B", axis="x", offset_mm=6000),
            GridLine(label="1", axis="y", offset_mm=0),
            GridLine(label="2", axis="y", offset_mm=4500.25),
        ),
    )
    skewed = Grid(
        id="G2",
        grid_type="skewed",
        origin_x_mm=12000,
        origin_y_mm=-300.5,
        angle_deg=17.5,
        lines=(GridLine(label="X1", axis="x", offset_mm=0.1),),
    )
    storeys = (
        Storey(id="GF", name="Ground floor", level_mm=0, height_mm=3500),
        Storey(id="L1", name="Level 1", level_mm=3500, height_mm=3000),
    )
    nodes = (
        Node(
            id="N1",
            x_mm=0,
            y_mm=0,
            grid_lines=(GridLineRef(grid_id="G1", label="A"), GridLineRef(grid_id="G1", label="1")),
        ),
        Node(id="N2", x_mm=6000, y_mm=0),
        Node(id="N3", x_mm=6000, y_mm=4500.25),
        Node(id="N4", x_mm=0.1 + 0.2, y_mm=4500.25),  # 0.30000000000000004 must survive
    )
    elements = (
        Column(id="C1", node="N1", storey_from="GF", storey_to="L1", b_mm=300, h_mm=300),
        Column(id="C2", node="N2", storey_from="GF", storey_to="GF", b_mm=300, h_mm=450),
        Beam(id="B1", storey_id="L1", start_node="N1", end_node="N2", b_mm=300, h_mm=600),
        Beam(
            id="B2",
            storey_id="L1",
            start_node="N2",
            end_node="N3",
            b_mm=250,
            h_mm=500,
            flange=BeamFlange(bf_mm=1200, hf_mm=150, flange_kind="L"),
        ),
        Wall(
            id="W1",
            storey_from="GF",
            storey_to="L1",
            polyline=("N3", "N4", "N1"),
            thickness_mm=200,
            is_core=True,
        ),
        Slab(id="S1", storey_id="L1", boundary=("B1", "B2", "W1"), thickness_mm=175),
        Slab(id="S2", storey_id="L1", boundary=("B1",), slab_type="one_way", thickness_mm=150),
        Foundation(id="F1", foundation_type="pad", supports=("C1",), soil_ref="SOIL1"),
        Foundation(id="F2", foundation_type="pad", supports=("C2",), soil_ref="SOIL1"),
        Foundation(id="F3", foundation_type="strip", supports=("W1",), soil_ref="SOIL2"),
    )
    loads = Loads(
        selected_types=("dead", "imposed", "wind"),
        cases=(
            LoadCase(id="DL", name="Dead", load_type="dead"),
            LoadCase(id="LL", name="Imposed", load_type="imposed"),
            LoadCase(id="WX", name="Wind +X", load_type="wind"),
        ),
        applied=(
            AreaLoad(
                id="L1",
                case_id="DL",
                target_id="S1",
                value_N_per_mm2=1.5e-3,
                description="Finishes",
                preset_id="LP1",
            ),
            LineLoad(id="L2", case_id="DL", target_id="B1", value_N_per_mm=7.25),
            PointLoad(id="L3", case_id="LL", target_id="B2", value_N=-25e3, position_mm=1250),
            PointLoad(id="L4", case_id="WX", target_id="C1", value_N=4000),
        ),
        library=(
            LoadPreset(
                id="LP1",
                name="Office floor",
                items=(PresetItem(load_type="dead", value_N_per_mm2=1.5e-3),),
            ),
        ),
        wall_helper_last=WallLoadInputs(
            mode="area_weight", height_mm=3000, weight_kN_per_m2=3.6, openings_percent=20
        ),
    )
    soils = (
        SoilProfile(
            id="SOIL1", name="Stiff clay", bearing_capacity_kPa=150, unit_weight_kN_per_m3=19
        ),
        SoilProfile(
            id="SOIL2", name="Dense sand", bearing_capacity_kPa=200, unit_weight_kN_per_m3=18.5
        ),
    )
    results = (
        ElementResult(
            element_id="B1",
            status="fail",
            input_hash="abc123",
            data={"steps": [{"id": "beam.B1.flexure.span1.K", "value": 0.0705}], "n": None},
        ),
        ElementResult(element_id="C1", status="out_of_date", input_hash="def456"),
    )
    lagos = timezone(timedelta(hours=1))
    overrides = (
        Override(
            id="O1",
            element_id="B1",
            field="tension_bars.span1",
            value="3Y20",
            reason="Matches site stock; deflection checked by hand",
            user="A. Engineer",
            timestamp=datetime(2026, 11, 16, 10, 0, 0, 123456, tzinfo=lagos),
        ),
        Override(
            id="O2",
            element_id="S1",
            field="thickness_mm",
            value=162.5,
            reason="Existing slab",
            user="A. Engineer",
            timestamp=CREATED,
        ),
    )
    drawing_edits = (
        DrawingEdit(
            drawing_id="beam:B1+B2",
            members=("B1+B2",),
            labels=(LabelMove(item_id="label:span1:bottom:1", dx_mm=10.5, dy_mm=-4.0),),
            dimensions=(DimensionMove(item_id="dim:span1", offset_mm=5.0, along_mm=-12.0),),
            notes=(DrawingNote(id="N1", text="See GA"),),
            title=TitleOverrides(number="S-101", revision="P2"),
        ),
    )
    return Project(
        meta=ProjectMeta(created=CREATED, modified=CREATED, app_version="0.1.0"),
        settings=settings,
        grids=(grid, skewed),
        storeys=storeys,
        nodes=nodes,
        elements=elements,
        loads=loads,
        soils=soils,
        results=results,
        overrides=overrides,
        drawing_edits=drawing_edits,
        title_block=TitleBlock(company="Metta Tech", drawn_by="A. Engineer"),
        view=ViewSettings(hidden_grid_ids=("G2",)),
    )
