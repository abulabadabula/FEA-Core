import BoltConnectionTool from './BoltConnectionTool';
import type { ToolProps } from '../../useToolState';

export default function BeamSpliceTool(props: ToolProps) {
  return <BoltConnectionTool {...props} connType="Beam splice" />;
}
