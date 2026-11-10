"""A test-only DesignCode.

Every number here is a placeholder chosen for the tests. None comes from BS 8110,
EC2 or any other code document. Never use FakeCode for design.
"""

from engine.codes import DesignCode, LoadCombination, LoadFactor


class FakeCode(DesignCode):
    @property
    def name(self) -> str:
        return "FAKE"

    @property
    def gamma_m_concrete(self) -> float:
        return 2.0  # placeholder, not a code value

    @property
    def gamma_m_steel(self) -> float:
        return 1.0  # placeholder, not a code value

    def uls_combinations(self) -> tuple[LoadCombination, ...]:
        return (
            LoadCombination(
                name="FAKE-ULS-1",
                limit_state="ULS",
                clause="Fake code cl. 1",
                factors={"dead": LoadFactor(2.0, 1.0), "imposed": LoadFactor(3.0, 0.0)},
            ),
            LoadCombination(
                name="FAKE-ULS-2",
                limit_state="ULS",
                clause="Fake code cl. 2",
                factors={
                    "dead": LoadFactor(2.0, 1.0),
                    "imposed": LoadFactor(2.0, 0.0),
                    "wind": LoadFactor(2.0, 0.0),
                },
            ),
        )

    def sls_combinations(self) -> tuple[LoadCombination, ...]:
        return (
            LoadCombination(
                name="FAKE-SLS-1",
                limit_state="SLS",
                clause="Fake code cl. 3",
                factors={"dead": LoadFactor(1.0, 1.0), "imposed": LoadFactor(1.0, 0.0)},
            ),
        )
