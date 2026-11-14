from molecule_editor.core.help_topics import context_help_topic, help_categories, search_help_topics, topic_id_for_relative_path

def test_help_search_ranks_matching_topics():
    results=search_help_topics('orbital'); assert results
    assert any(r.topic_id in {'gaussian_results','cube_esp_surface'} for r in results)

def test_help_search_requires_all_terms_and_empty_query_is_empty():
    assert search_help_topics('')==()
    results=search_help_topics('Gaussian spectrum'); assert results and results[0].topic_id=='gaussian_results'

def test_help_registry_and_context_routes():
    categories=help_categories(); assert categories[:2]==('はじめに','分子編集')
    assert topic_id_for_relative_path('user/tutorials/gaussian_results.md')=='gaussian_results'
    assert context_help_topic('EMPTY')=='quick_start'
    assert context_help_topic('BUILDER')=='molecule_editing'
    assert context_help_topic('INPUT_SETUP')=='calculation_setup'
    assert context_help_topic('CRYSTAL_VIEWER')=='crystal_contacts'
    assert context_help_topic('RESULT_VIEWER',source_format='gaussian_fchk')=='cube_esp_surface'
