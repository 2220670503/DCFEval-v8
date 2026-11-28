"""Harbor entry point with scenario weights and important checks specific to v6."""

from importlib.util import module_from_spec, spec_from_file_location


if __package__:
    from dcfgen.templates import verify
else:
    import verify


def assess(submission, spec, soffice):
    # Local QA can score multiple case families concurrently.
    implementation = spec_from_file_location(
        "dcfeval_v6_base_verifier", verify.__file__
    )
    grader = module_from_spec(implementation)
    implementation.loader.exec_module(grader)
    grader.WEIGHTS = spec["weights"]
    grader.KEY_VALUATION_CELLS = set(spec["key_cells"])
    grader.TOTAL_VERIFICATION_SEC = 230
    return grader.assess(submission, spec, soffice)


if __name__ == "__main__":
    verify.assess = assess
    verify.main()
